"""The output of the `hs` commands: the exit codes, one JSON document, one line, an error, and the
number formats."""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from typing import Any

from hydrosandbox.errors import InvalidCraft

SUCCESS, GATE_FAILED, ERROR = 0, 1, 2
"""The exit codes."""


def vec(values: Sequence[float]) -> str:
    return "(" + ", ".join(f"{value:.4f}" for value in values) + ")"


def emit(document: dict[str, Any]) -> None:
    """Print one JSON document to stdout."""
    print(json.dumps(document, indent=1))


def line(kind: str, message: str) -> str:
    """`kind: message` on one line."""
    return f"{kind}: " + " ".join(part.strip() for part in message.splitlines() if part.strip())


def fail(document: dict[str, Any], *, as_json: bool, code: int = ERROR) -> int:
    if as_json:
        emit({"error": document})
    elif document["kind"] == InvalidCraft.__name__:
        for item in document["data"]["errors"]:
            message = " ".join(part.strip() for part in item["message"].splitlines())
            print(f"{item['file']}:{item['line']}: {message}", file=sys.stderr)
    else:
        print(line(document["kind"], document["message"]), file=sys.stderr)
    return code
