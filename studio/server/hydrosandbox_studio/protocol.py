"""The protocol between the server and its clients (version 6): JSON text frames on one websocket.

Each message of the server has `type` and `t_s` (the seconds since the start of the session).
The binary frames of a message come after it, one for each entry of its `arrays` (`dtype`
`"f4"`, `"u4"` or `"f8"`, little-endian). A client sends `{type: "open", protocol: 6, role}`
first. The role is `"page"` (also with no `role`), `"editor"` (the language server of an
editor) or `"tap"` (the link to a running plant; it also gives `source: "plant"`). A different
version, a role that is not known, a tap with no source `"plant"`, or a first message that is
not `open` (a binary frame too), gets `{type: "refused", message}` and a close. After `open` the
server reads `{type: "stop", job}`, `{type: "set_param", name, value, set}`, `{type: "use_set",
set}`, `{type: "reveal", file, line, code}`, `{type: "select", things}` and, of a page only,
`{type: "live_command", id, action, steps}` (`page_message`) and drops each other message. The
`set` of `set_param` is the set in use that the page showed when the person changed the value
(null: the written values, or no params file): the worker writes nothing when it is not the set
in use of the file now.

`select` and `reveal` (`RELAYED`) go between the clients and are not held. A `select` of an
editor (the things of the line of its cursor) goes to each page. A `reveal` of a page (the
file, the line and the `craft.code` of a thing that the person picked) goes to each editor. An
editor gets only the types of `EDITOR_TYPES` and the `reveal` messages, with no binary frame.

A tap gets only the types of `TAP_TYPES`, with no binary frame. The server reads only the
messages of `LIVE_TYPES` of a tap (`tap_message`, design 12.4 of the live desk), each with its
binary frames (`TapFrames`). The server adds the fields that only it knows: `t_s`, the `since_s`
of `live_link` and the `dropped` of `live_samples`; the state `"no tap"` is the state of the
server when no tap is linked. One tap is linked to a session at a time.
"""

from __future__ import annotations

import json
import math
from typing import Any

PROTOCOL = 6
"""The version of the protocol."""
LONGEST = 256
"""The most characters of a text in a message of a client: the name of a parameter or of a set,
a file, a code, the key of a thing."""
MOST_THINGS = 64
"""The most things in a `select` message."""
MOST_LINES = 1_000_000
"""The largest line in a `reveal` message. A craft file has much fewer lines."""
ROLES = ("page", "editor", "tap")
"""The roles of a client. No `role` in `open` is a page."""
EDITOR_TYPES = ("picture", "error", "craft", "solve")
"""The types of the messages of the worker that an editor gets."""
TAP_TYPES = ("session", "picture", "craft", "params")
"""The types of the messages that a tap gets (design 12.3): the tap knows the craft file, its
code digest and the params set in use."""
LIVE_TYPES = ("live_link", "live_run", "live_pose", "live_samples", "live_diagnostics",
              "live_reply")
"""The types of the messages of a tap (`tap_message`)."""
RELAYED = ("select", "reveal")
"""The messages that go from one kind of client to the other (`Session.relay`)."""
SOURCES = ("plant",)
"""The sources of a tap (design 12.1; `"boat"` later)."""
TAP_LINKED = "a tap is linked already"
"""The refusal of a second tap of a session (design 11)."""
ACTIONS = ("reset", "pause", "resume", "step")
"""The actions of a `live_command` and of a `live_reply` (design 8.4)."""
MOST_STEPS = 2000
"""The most steps of a `live_command` `step`: `MAX_STEPS_PER_CALL` of the plant node
(`ros/src/hs_plant/hs_plant/plant_node.py`; no source there)."""
TAP_STATES = ("no plant", "waiting", "running", "paused", "faulted", "stale")
"""The states of the link that a tap gives (design 8.2). The state `"no tap"` is of the server."""
MATCHES = ("same", "other", "unknown")
"""The match of the craft of the plant and the craft file (`live_run.match`)."""
MODES = ("realtime", "lockstep")
"""The modes of a plant (`live_run.mode`)."""
LEVELS = ("ok", "warn", "error", "stale")
"""The levels of a diagnostics status (`DiagnosticStatus` 0, 1, 2, 3)."""
SERVICES = ("reset", "pause", "step")
"""The services of the plant that a tap sees on the ROS graph (`live_run.services`)."""
DTYPE_BYTES = {"f4": 4, "u4": 4, "f8": 8}
"""The bytes of one number of each `dtype` of an array entry."""
POSE_ARRAYS = (("frame_rotations", "f4", (3, 3)), ("frame_positions", "f4", (3,)))
"""The arrays of a `live_pose` with one row for each name of `frames`, in this order; then
`body_rotation` f4 (3, 3) (`BODY_ROTATION`)."""
BODY_ROTATION = ("body_rotation", "f4", (3, 3))
SAMPLE_ARRAYS = (("time_s", "f8", ()), ("value", "f4", ()))
"""The arrays of a `live_samples`, each with one value for each row."""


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
    if document.get("protocol") != PROTOCOL and document.get("role") == "tap":
        # the remedies in the order of their cost: an old tap process, an old build
        return (f"the tap uses protocol {document.get('protocol')!r} and the server uses "
                f"protocol {PROTOCOL}: start the tap again; if that does not help, build the "
                "ROS packages again (pixi run -e ros build-ros)")
    if document.get("protocol") != PROTOCOL:
        # the remedies in the order of their cost: an old tab, an old server, an old page
        return (f"the page uses protocol {document.get('protocol')!r} and the server uses "
                f"protocol {PROTOCOL}: load the page again; if that does not help, start the "
                "server again; if that does not help, build the page again "
                "(pixi run -e studio build-page)")
    if document.get("role", "page") not in ROLES:
        return (f"the role {document['role']!r} is not known: a client is a page, an editor "
                "or a tap")
    if document.get("role") == "tap" and document.get("source") not in SOURCES:
        return (f"the tap has the source {document.get('source')!r}: the server knows only the "
                f"source {SOURCES[0]!r}")
    return None


def role(text: str) -> str:
    """The role of the client of the first message `text` (a message that `refusal` passed)."""
    return str(json.loads(text).get("role", "page"))


def page_message(text: str | None, role: str = "page") -> dict[str, Any] | None:
    """The message `text` of a client of the role `role` after `open`: `{"type": "stop", "job":
    int}`, `{"type": "set_param", "name": str, "value": float, "set": str | None}` (a name, a
    finite number, and the set that the page showed), `{"type": "use_set", "set": str | None}`
    (None: the written values), `{"type": "reveal", "file": str, "line": int, "code": str}` (a
    line from 1 to `MOST_LINES`), `{"type": "select", "things": [str, ...]}` (1 to
    `MOST_THINGS` keys) or, of a page only (design 11), `{"type": "live_command", "id": int,
    "action": str, "steps": int | None}` (an action of `ACTIONS`; `steps` from 1 to
    `MOST_STEPS` for `step`, else None). A name, a set, a file, a code or a key is a text of 1
    to `LONGEST` characters. None for a binary frame, a text that is not JSON (also a number
    with too many digits), a type that the server does not read, or a field that is missing or
    of a wrong type."""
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
    if kind == "live_command" and role == "page" and "steps" in document:
        number, action, steps = document.get("id"), document.get("action"), document["steps"]
        if _whole(number) and action in ACTIONS and (
                (action == "step" and _whole(steps) and 0 < steps <= MOST_STEPS)
                or (action != "step" and steps is None)):
            return {"type": "live_command", "id": number, "action": action, "steps": steps}
    return None


class Invalid(Exception):
    """A field of a message of a tap is missing or not of its form (`tap_message`)."""


def tap_message(text: str | None) -> dict[str, Any] | None:
    """The message `text` of a tap after `open`, read field by field as design 12.4 gives
    each type of `LIVE_TYPES`; each field is necessary, and a field that is not in 12.4 is not
    passed (the server adds `t_s`, the `since_s` of `live_link` and the `dropped` of
    `live_samples`). Each number is finite. A count (`epoch`, `step`, `lost`, `first`,
    `count`) is a whole number from 0, `thinned_by` from 1, an `id` any whole number. A name
    (of a frame, a channel, a sensor, a control, an angle, a speed) is a text of one or more
    characters; other texts (a note, a message, a row) can be empty. The arrays of a
    `live_pose` are `frame_rotations` f4 (n, 3, 3), `frame_positions` f4 (n, 3) and
    `body_rotation` f4 (3, 3), with n the number of `frames`; those of a `live_samples` are
    `time_s` f8 (n) and `value` f4 (n), and the rows of each channel are in 0 to n. The
    binary frames are not read here (`TapFrames`). None for a binary frame, a text that is not
    JSON, a type that is not of `LIVE_TYPES` (also `live_tree`: the server makes it), or a
    field that is missing or not of its form."""
    if text is None:
        return None
    try:
        document: Any = json.loads(text)
    except (ValueError, RecursionError):  # not JSON, a number with too many digits, or too deep
        return None
    if not isinstance(document, dict):
        return None
    read = _READERS.get(str(document.get("type")))
    if read is None:
        return None
    try:
        return {"type": document["type"], **read(document)}
    except Invalid:
        return None


def frame_bytes(entry: dict[str, Any]) -> int:
    """The bytes of the binary frame of the array entry `entry` (a checked entry)."""
    count = 1
    for size in entry["shape"]:
        count *= size
    return DTYPE_BYTES[entry["dtype"]] * count


class TapFrames:
    """Join each message of a tap with its binary frames, one item of the websocket at a time
    (`take`). A message that is not whole (`tap_message`) is dropped. A binary frame that no
    message waits for is dropped. A frame whose size is not that of its entry (`frame_bytes`)
    drops its message; the next frames of that message are then dropped one by one. A text
    that comes before the last frame of a message drops that message and is read."""

    def __init__(self) -> None:
        self._message: dict[str, Any] | None = None
        self._frames: list[bytes] = []

    def take(self, text: str | None, data: bytes | None = None
             ) -> tuple[dict[str, Any], list[bytes]] | None:
        """Take one item: a text (`text`) or a binary frame (`data`). The message and its
        frames when this item completes a message, else None."""
        if text is not None:
            message = tap_message(text)
            self._message, self._frames = None, []
            if message is None:
                return None
            if not message.get("arrays"):
                return message, []
            self._message = message
            return None
        if self._message is None or data is None:
            return None
        entries = self._message["arrays"]
        if len(data) != frame_bytes(entries[len(self._frames)]):
            self._message, self._frames = None, []
            return None
        self._frames.append(data)
        if len(self._frames) < len(entries):
            return None
        whole = (self._message, self._frames)
        self._message, self._frames = None, []
        return whole


def _field(document: Any, key: str) -> Any:
    if not isinstance(document, dict) or key not in document:
        raise Invalid(key)
    return document[key]


def _of(document: Any, key: str, words: tuple[str, ...]) -> str:
    value = _field(document, key)
    if not isinstance(value, str) or value not in words:
        raise Invalid(key)
    return value


def _text(document: Any, key: str, *, empty: bool = True, none: bool = False) -> str | None:
    value = _field(document, key)
    if value is None and none:
        return None
    if not isinstance(value, str) or (not empty and not value):
        raise Invalid(key)
    return value


def _label(value: Any) -> str:
    """A name: a text of one or more characters."""
    if not isinstance(value, str) or not value:
        raise Invalid("name")
    return value


def _number(document: Any, key: str) -> float:
    number = _finite(_field(document, key))
    if number is None:
        raise Invalid(key)
    return number


def _number_or_none(document: Any, key: str) -> float | None:
    return None if _field(document, key) is None else _number(document, key)


def _count(document: Any, key: str, *, least: int = 0) -> int:
    value = _field(document, key)
    if not isinstance(value, int) or isinstance(value, bool) or value < least:
        raise Invalid(key)
    return value


def _count_or_none(document: Any, key: str) -> int | None:
    return None if _field(document, key) is None else _count(document, key)


def _flag(document: Any, key: str) -> bool:
    value = _field(document, key)
    if not isinstance(value, bool):
        raise Invalid(key)
    return value


def _list(document: Any, key: str) -> list[Any]:
    value = _field(document, key)
    if not isinstance(value, list):
        raise Invalid(key)
    return value


def _vector(document: Any, key: str, size: int = 3) -> list[float]:
    numbers = [number for number in map(_finite, _list(document, key)) if number is not None]
    if len(numbers) != size or len(document[key]) != size:
        raise Invalid(key)
    return numbers


def _numbers_by_name(document: Any, key: str) -> dict[str, float]:
    value = _field(document, key)
    if not isinstance(value, dict):
        raise Invalid(key)
    return {_label(name): _number(value, name) for name in value}


def _arrays(document: Any, wanted: list[tuple[str, str, list[int]]]) -> list[dict[str, Any]]:
    """The array entries of `document`: exactly `wanted` (name, dtype, shape), in its order."""
    entries = _list(document, "arrays")
    if len(entries) != len(wanted):
        raise Invalid("arrays")
    found = []
    for entry, (name, dtype, shape) in zip(entries, wanted, strict=True):
        if (_field(entry, "name") != name or _field(entry, "dtype") != dtype
                or _field(entry, "shape") != shape
                or not all(_whole(size) for size in entry["shape"])):
            raise Invalid("arrays")
        found.append({"name": name, "dtype": dtype, "shape": list(shape)})
    return found


def _link(document: Any) -> dict[str, Any]:
    return {"state": _of(document, "state", TAP_STATES),
            "note": _text(document, "note", none=True),
            "source": _of(document, "source", SOURCES)}


def _run(document: Any) -> dict[str, Any]:
    services = _field(document, "services")
    return {
        "run_file": _text(document, "run_file"),
        "craft_name": _text(document, "craft_name"),
        "match": _of(document, "match", MATCHES),
        "match_reason": _text(document, "match_reason", none=True),
        "mode": _of(document, "mode", MODES),
        "realtime_factor": _number(document, "realtime_factor"),
        "dt_s": _number(document, "dt_s"),
        "controller_period_s": _number(document, "controller_period_s"),
        "epoch": _count(document, "epoch"),
        "paused": _flag(document, "paused"),
        "sensors": [{"name": _label(_field(sensor, "name")),
                     "period_s": _number(sensor, "period_s")}
                    for sensor in _list(document, "sensors")],
        "controls": [_label(control) for control in _list(document, "controls")],
        "services": {name: _flag(services, name) for name in SERVICES},
        "rows": [{"label": _text(row, "label"), "text": _text(row, "text")}
                 for row in _list(document, "rows")],
    }


def _pose(document: Any) -> dict[str, Any]:
    frames = [_label(name) for name in _list(document, "frames")]
    water, truth = _field(document, "water"), _field(document, "truth")
    n = len(frames)
    return {
        "epoch": _count(document, "epoch"),
        "step": _count(document, "step"),
        "time_s": _number(document, "time_s"),
        "frames": frames,
        "water": {"normal": _vector(water, "normal"), "offset_m": _number(water, "offset_m")},
        "truth": {"position_ned_m": _vector(truth, "position_ned_m"),
                  "quaternion_wxyz": _vector(truth, "quaternion_wxyz", 4),
                  "velocity_body_ms": _vector(truth, "velocity_body_ms"),
                  "rate_body_rads": _vector(truth, "rate_body_rads"),
                  "roll_rad": _number(truth, "roll_rad"),
                  "pitch_rad": _number(truth, "pitch_rad")},
        "angles": _numbers_by_name(document, "angles"),
        "speeds": _numbers_by_name(document, "speeds"),
        "outside": [_label(name) for name in _list(document, "outside")],
        "lost": _count(document, "lost"),
        "realtime_measured": _number_or_none(document, "realtime_measured"),
        "arrays": _arrays(document, [*((name, dtype, [n, *shape])
                                       for name, dtype, shape in POSE_ARRAYS),
                                     (BODY_ROTATION[0], BODY_ROTATION[1],
                                      list(BODY_ROTATION[2]))]),
    }


def _samples(document: Any) -> dict[str, Any]:
    entries = _list(document, "arrays")
    first_shape = _field(entries[0], "shape") if entries else None
    if not (isinstance(first_shape, list) and len(first_shape) == 1 and _whole(first_shape[0])
            and first_shape[0] >= 0):
        raise Invalid("arrays")
    n = first_shape[0]
    channels = []
    for channel in _list(document, "channels"):
        first, count = _count(channel, "first"), _count(channel, "count")
        if first + count > n:
            raise Invalid("count")
        channels.append({"name": _label(_field(channel, "name")),
                         "unit": _text(channel, "unit", none=True),
                         "first": first, "count": count,
                         "thinned_by": _count(channel, "thinned_by", least=1),
                         "lost": _count_or_none(channel, "lost")})
    return {"epoch": _count(document, "epoch"), "channels": channels,
            "arrays": _arrays(document, [(name, dtype, [n]) for name, dtype, _ in SAMPLE_ARRAYS])}


def _diagnostics(document: Any) -> dict[str, Any]:
    return {"statuses": [
        {"name": _label(_field(status, "name")), "hardware_id": _text(status, "hardware_id"),
         "level": _of(status, "level", LEVELS), "message": _text(status, "message"),
         "values": [{"key": _text(pair, "key"), "value": _text(pair, "value")}
                    for pair in _list(status, "values")],
         "stamp_s": _number(status, "stamp_s")}
        for status in _list(document, "statuses")]}


def _reply(document: Any) -> dict[str, Any]:
    number = _field(document, "id")
    if not _whole(number):
        raise Invalid("id")
    return {"id": number, "action": _of(document, "action", ACTIONS),
            "success": _flag(document, "success"), "message": _text(document, "message")}


_READERS: dict[str, Any] = {"live_link": _link, "live_run": _run, "live_pose": _pose,
                            "live_samples": _samples, "live_diagnostics": _diagnostics,
                            "live_reply": _reply}
"""The reader of each type of `LIVE_TYPES`: the fields of the message after `type`."""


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
