"""Small helpers of the messages: numbers for JSON, paths from the folder of the top file, the
values of the text. No rule of geometry."""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np

import hydrosandbox as hs

KINDS = {".yaml": "yaml", ".yml": "yaml", ".csv": "csv"}
"""The kind of a file of the session, by its suffix. The session sends only these files (the
`session` message); the files of a piece are of these kinds too."""


def number(value: Any) -> float | None:
    """A finite number as a float; None for None, NaN and infinity."""
    if value is None:
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def vector(values: Any) -> list[float | None]:
    """The numbers of an array or a tuple (`number` of each)."""
    return [number(value) for value in np.asarray(values, dtype=float).reshape(-1)]


def relative(path: str | Path, folder: Path) -> str:
    """The path from `folder`, with `/`."""
    return Path(os.path.relpath(path, folder)).as_posix()


def written(value: Any) -> str | None:
    """A value of the text as text: a number as Python writes it, a bool as YAML writes it."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)
    return str(value)


def named(data: Mapping[str, Any], key: str) -> dict[str, Any]:
    """The map at `key` of `data`; `{}` when there is none."""
    value = data.get(key)
    return value if isinstance(value, dict) else {}


def value_at(data: Any, path: tuple[Any, ...]) -> Any:
    """The value at `path` of plain data; None when there is none."""
    node = data
    for step in path:
        if isinstance(node, dict):
            node = node.get(step)
        elif isinstance(node, list) and isinstance(step, int) and 0 <= step < len(node):
            node = node[step]
        else:
            return None
    return node


def descriptions(text: hs.craft.Text) -> list[tuple[str | None, Any]]:
    """The top description and each piece description, with the name of the piece."""
    return [(None, text.description), *text.pieces.items()]
