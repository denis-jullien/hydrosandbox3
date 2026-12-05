"""What the editor shows of a picture of the studio server: the findings on their lines, the
hover of a thing, the outline and the line `Open the studio`.

Each answer is of the saved text of the craft file, or there is no answer. The buffer of the
editor is in step with a message of the studio server when its lines are the lines of the saved
file and the SHA-256 of the saved file is the `code` of the message (`in_step`). The saved file
is read from the disk at each use (`saved`). Each line number of a message starts at 1; each
position of the editor starts at 0 and counts the characters in UTF-16 units.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hydrosandbox_studio.lsp.lines import call_end, craft_line, split_lines, things_at

SOURCE = "hs"
"""The source of each finding: the editor shows it beside the words."""
OPEN_STUDIO = "hs.openStudio"
"""The command of the editor that opens the page of the studio (one argument: the URI)."""
OPEN_TITLE = "Open the studio"
"""The words of the line above `def craft(`."""
ERROR, WARNING, HINT = 1, 2, 4
"""The severities of a finding."""
OBJECT = 19
"""The kind of a symbol of a thing."""

Message = Mapping[str, Any]


@dataclass(frozen=True)
class Saved:
    """The saved craft file: the SHA-256 (hex) of its bytes and its lines."""

    digest: str
    lines: tuple[str, ...]


def saved(path: Path) -> Saved | None:
    """The saved file `path` now, or None when it cannot be read."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    text = data.decode("utf-8", errors="replace")
    return Saved(hashlib.sha256(data).hexdigest(), tuple(split_lines(text)))


def in_step(text: str, code: str | None, now: Saved | None) -> bool:
    """True when the buffer `text` is the saved file `now` and `code` is its digest."""
    return (now is not None and code is not None and code == now.digest
            and tuple(split_lines(text)) == now.lines)


def findings(error: Message | None, craft: Message | None, solve: Message | None, text: str,
             now: Saved | None, error_shown: bool) -> list[dict[str, Any]] | None:
    """The findings of the saved file `now`, or None when they are not known.

    They are not known while the buffer `text` is not the saved text, while the held `error`
    or `craft` is of another text, and while the mesh of the picture of `craft` is not made
    (no `solve` of that picture, or its mesh waits). With a held `error` of the saved text, or
    with no text (`code` null), the findings are that error only. With no error: a mesh that
    failed, the failed checks and the warnings of `solve` (`check_findings`). `craft` is the
    held craft of the held picture (None when the held picture is a later one). When the last
    list that was published had an error (`error_shown`) and the session dropped it, the list
    is empty until the mesh is made."""
    if now is None or tuple(split_lines(text)) != now.lines:
        return None
    if error is not None:
        code = error.get("code")
        return [error_finding(error, text)] if code is None or code == now.digest else None
    if (craft is not None and solve is not None and craft.get("code") == now.digest
            and solve.get("picture") == craft.get("picture")
            and solve["mesh"]["state"] != "waiting"):
        return check_findings(craft, solve, text)
    return [] if error_shown else None


def error_finding(error: Message, text: str) -> dict[str, Any]:
    """The finding of a held `error`: an Error on its line. An error with no line, or with a
    line that the text does not have, is on the line of `def craft(`. (The server gives the
    line only for an error of the craft file itself.)"""
    found = split_lines(text)
    line = error.get("line")
    if not isinstance(line, int) or isinstance(line, bool) or not 0 < line <= len(found):
        line = craft_line(text) or 1
    return _finding(found, line, ERROR, str(error.get("message")))


def check_findings(craft: Message, solve: Message, text: str) -> list[dict[str, Any]]:
    """The findings of a made mesh: a mesh that failed (an Error `the mesh failed:
    <message>` on the line of the thing `solve`), each failed check (an Error, `<name>:
    <message>`), then each warning (a Warning; a Hint for a warning of the thing `solve`),
    each on the line of its thing. A thing with no line is on the line of `def craft(`. A mesh
    that the person stopped is also `failed`, but its message is a warning of the thing
    `solve`: it is a Hint only."""
    found = split_lines(text)
    things = craft.get("things", {})
    home = craft_line(text) or 1

    def line_of(key: object) -> int:
        line = things.get(key, {}).get("line") if isinstance(key, str) else None
        return line if isinstance(line, int) and 0 < line <= len(found) else home

    out = []
    mesh = solve.get("mesh", {})
    message = mesh.get("message")
    hints = [each.get("text") for each in solve.get("warnings", ())
             if each.get("thing") == "solve"]
    if mesh.get("state") == "failed" and message is not None and message not in hints:
        out.append(_finding(found, line_of("solve"), ERROR, f"the mesh failed: {message}"))
    out += [_finding(found, line_of(each.get("thing")), ERROR,
                     f"{each.get('name')}: {each.get('message')}")
            for each in solve.get("checks", ()) if each.get("state") != "good"]
    out += [_finding(found, line_of(each.get("thing")),
                     HINT if each.get("thing") == "solve" else WARNING, str(each.get("text")))
            for each in solve.get("warnings", ())]
    return out


def hover(craft: Message, text: str, line: int) -> dict[str, Any] | None:
    """The hover of `line`: for each thing of the line, its kind and label in bold, then one
    line `- <label>: <text>` for each row. Two things are apart by a rule. None when the line
    has no thing."""
    things = craft.get("things", {})
    keys = things_at(things, text, line)
    if not keys:
        return None
    parts = []
    for key in keys:
        thing = things[key]
        rows = [f"- {row.get('label')}: {row.get('text')}" for row in thing.get("rows", ())]
        parts.append("\n\n".join([f"**{_title(thing)}**", *(["\n".join(rows)] if rows else [])]))
    return {"contents": {"kind": "markdown", "value": "\n\n---\n\n".join(parts)}}


def symbols(craft: Message, text: str) -> list[dict[str, Any]]:
    """One symbol for each thing with a line, in the order of the lines: its name is
    `<kind> <label>`, its range is the call that starts on its line, and its selection is that
    line."""
    found = split_lines(text)
    things = [thing for thing in craft.get("things", {}).values()
              if isinstance(thing.get("line"), int) and 0 < thing["line"] <= len(found)]
    out = []
    for thing in sorted(things, key=lambda each: each["line"]):
        line = thing["line"]
        end = min(call_end(text, line), len(found))
        out.append({"name": _title(thing), "kind": OBJECT,
                    "range": {"start": {"line": line - 1, "character": 0},
                              "end": {"line": end - 1, "character": _units(found[end - 1])}},
                    "selectionRange": {"start": {"line": line - 1, "character": 0},
                                       "end": {"line": line - 1,
                                               "character": _units(found[line - 1])}}})
    return out


def lens(uri: str, text: str) -> list[dict[str, Any]]:
    """The line `Open the studio` above `def craft(`; none for a text with no such line."""
    line = craft_line(text)
    if line is None:
        return []
    place = {"line": line - 1, "character": 0}
    return [{"range": {"start": place, "end": place},
             "command": {"title": OPEN_TITLE, "command": OPEN_STUDIO, "arguments": [uri]}}]


def first_character(line: str) -> int:
    """The position (UTF-16 units) of the first character of `line` that is not a blank."""
    return _units(line[:len(line) - len(line.lstrip())])


def _finding(found: Sequence[str], line: int, severity: int, message: str) -> dict[str, Any]:
    text = found[line - 1]
    return {"range": {"start": {"line": line - 1, "character": first_character(text)},
                      "end": {"line": line - 1, "character": _units(text)}},
            "severity": severity, "source": SOURCE, "message": message}


def _title(thing: Message) -> str:
    """`<kind> <label>`; a `_` of the kind is a space."""
    return f"{str(thing.get('kind')).replace('_', ' ')} {thing.get('label')}"


def _units(text: str) -> int:
    """The length of `text` in UTF-16 units."""
    return len(text.encode("utf-16-le")) // 2
