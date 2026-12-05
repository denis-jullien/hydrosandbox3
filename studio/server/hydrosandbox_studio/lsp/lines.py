"""The lines of a craft file, from its text: is it a craft file, the line of `def craft(`, and
the things of a line.

The things of a line are the things that the line declares (the `line` of a thing of the
`craft` message). Else they are the things of the first line of a call around the line, from
the inside out: so each line of the call that makes a thing finds that thing. Each line number
here starts at 1. A text that is not Python has no calls: a line finds only the things that it
declares.
"""

from __future__ import annotations

import ast
import functools
import re
from collections.abc import Mapping
from typing import Any

CRAFT_START = "def craft("
"""The start of the line that makes a Python file a craft file (no indent)."""
BREAK = re.compile(r"\r\n|\r|\n")
"""The line breaks of the Language Server Protocol and of Python."""


def split_lines(text: str) -> list[str]:
    """The lines of `text` (no break at their end). A break at the end of the text gives an
    empty last line."""
    return BREAK.split(text)


def is_craft_file(text: str) -> bool:
    """True when a line of `text` starts with `def craft(` (no indent). The test reads no
    syntax tree: a craft file with a syntax error is still a craft file."""
    return craft_line(text) is not None


def craft_line(text: str) -> int | None:
    """The first line of `text` that starts with `def craft(`, or None."""
    return next((number for number, line in enumerate(split_lines(text), start=1)
                 if line.startswith(CRAFT_START)), None)


def lines_around(text: str, line: int) -> list[int]:
    """`line`, then the first line of each call of `text` that holds `line`, from the inside
    out, each line one time. A text that is not Python gives `[line]`."""
    found = [line]
    holders = [(start, end) for start, end in _calls(text) if start <= line <= end]
    for start, _ in sorted(holders, key=lambda span: (span[1] - span[0], -span[0])):
        if start not in found:
            found.append(start)
    return found


def call_end(text: str, line: int) -> int:
    """The last line of the longest call of `text` that starts on `line`; `line` when no call
    starts there (also for a text that is not Python)."""
    return max((end for start, end in _calls(text) if start == line), default=line)


def things_at(things: Mapping[str, Mapping[str, Any]], text: str, line: int) -> list[str]:
    """The keys of the things of `line` (module docstring), in the order of `things`."""
    for each in lines_around(text, line):
        found = [key for key, thing in things.items() if thing.get("line") == each]
        if found:
            return found
    return []


@functools.lru_cache(maxsize=8)
def _calls(text: str) -> tuple[tuple[int, int], ...]:
    """The first and the last line of each call of `text`; none when it is not Python."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):  # ValueError: a null byte
        return ()
    return tuple((node.lineno, node.end_lineno or node.lineno) for node in ast.walk(tree)
                 if isinstance(node, ast.Call))
