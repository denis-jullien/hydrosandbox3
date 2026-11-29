"""Errors of hydrosandbox.

Each error has a kind, a text message and a data dictionary. A program reads the data. A person
reads the message. The kind is the class name.
"""

from __future__ import annotations

import difflib
import math
from collections.abc import Iterable, Mapping
from typing import Any


class HsError(Exception):
    """The base of all hydrosandbox errors. It holds a message and a data dictionary."""

    text: Any = None
    """The text of a craft (`hydrosandbox.craft.result.Text`) when `hs.craft.load` raised the error,
    else None."""

    def __init__(self, message: str, *, data: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message: str = message
        self.data: dict[str, object] = dict(data) if data is not None else {}

    def __reduce__(self) -> tuple[Any, ...]:
        """Pickle the kind, the message and the data; `text` is dropped (it is None after
        `pickle.loads`): it holds read-only maps that cannot be pickled."""
        state = {key: value for key, value in self.__dict__.items() if key != "text"}
        return type(self), self.args, state

    @property
    def kind(self) -> str:
        """The name of the error class."""
        return type(self).__name__

    def document(self) -> dict[str, object]:
        """The error as a plain dictionary: kind, message and data. The data is a copy made of
        plain JSON values: a NumPy scalar becomes a Python number, a tuple or a set a list, a
        mapping key a text, NaN and infinity the text `"nan"`, `"inf"` or `"-inf"`, and any other
        object its text. So `json.dumps(document, allow_nan=False)` works."""
        return {"kind": self.kind, "message": self.message, "data": _plain(self.data)}


class UnknownKeys(HsError):
    """An argument has keys that the receiver does not know."""


class MissingKeys(HsError):
    """An argument does not have keys that the receiver needs."""


class DuplicateName(HsError):
    """Two objects have the same name where names must be unique."""


class LooksLikeDegrees(HsError):
    """A value in radians is so large that it is probably in degrees."""


class UnitMismatch(HsError):
    """A value has a unit that is not the expected unit."""


class InvalidGeometry(HsError):
    """A geometry is not valid: for example, a zero length or a self-intersection."""


class GateFailed(HsError):
    """A build gate found a problem. The gate reports. It does not repair."""


class InvalidDefinition(HsError):
    """A definition is not valid for a reason that no other kind names."""


class InvalidCraft(HsError):
    """The files of a craft have one error or more. `data["errors"]` is a list with one dictionary
    for each error: `kind`, `message`, `file`, `line`, `column`, `path` and, where it applies,
    `nearest`, `row` and `column_name`. The message has one line for each error:
    `<file>:<line>: <message>`."""

    @classmethod
    def from_errors(cls, errors: list[dict[str, object]]) -> InvalidCraft:
        """The error for a list of error dictionaries. The list must not be empty."""
        lines = [f"{item['file']}:{item['line']}: {item['message']}" for item in errors]
        return cls("\n".join(lines), data={"errors": list(errors)})


class NeedsKept(HsError):
    """`hs.craft.load(..., costly="kept")` needs a result that the store does not have, and the
    craft cannot be made without it (the cut of a STEP solid gives the sections of a part). The
    data has `kind` and `key` (of the store), `job` (JSON data: `hs.craft.steps.run(kind, job)`
    makes the result) and the place of the source in the file (`file`, `line`, `column`, `path`).
    Run the step, put its result in the store, and load again."""


class OverBudget(HsError):
    """A reference file gives more triangles than the budget of the reader
    (`hs.reference.read`). The data has `count` (the triangles counted when the reader stopped),
    `budget` and `file`. The message says how to make the reference smaller. No array over the
    budget was made. Also a STEP or a Rhino file over the size limit of its format, before it is
    read: the data has `size_mb`, `largest_mb` and `file`."""


class NoDevice(HsError):
    """The GPU engine cannot start: there is no CUDA device, or the name is not that of a CUDA
    device. The message names `engine="reference"`, the engine that needs no GPU."""


class IllPosedTrim(HsError):
    """A trim problem that cannot be solved as given: the count of free unknowns is not the
    count of solved rows, or a pin, a tie or a guess breaks a rule (design 19.32). The count
    rule is of 19.32; only the class name is a call of the trim plan (no source). The data names
    the handles."""


class RankDeficient(HsError):
    """The rows of a trim do not determine its free unknowns: the Jacobian has a rank below the
    count of the unknowns. The data names the unknowns that no row sees and the rows that depend
    on the others (the form of `analysis/trim.py` of pycontrol)."""


class TrimFailed(HsError):
    """A trim did not reach its tolerance, or a march of the trim did not settle or had a fault.
    The data has `reason`, the `values`, the `rows`, the `history` of the iterations and the
    `tolerance` for a solve that does not converge. For a march (`settle`): `ranges` (the range of
    each of the six rows over the last two windows), `steps` and `tolerance` for a march that
    does not settle, or `step` for a step with a fault; `health` in both. A failure of `linearize`
    has the data of the march and `column` and `sign` (the column whose march failed)."""


def _plain(value: object) -> object:
    """A copy of `value` made of `None`, `bool`, `int`, `float`, `str`, lists and dictionaries."""
    if value is None or isinstance(value, bool | str):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        return float(value) if math.isfinite(value) else str(float(value))
    item = getattr(value, "item", None)
    if hasattr(value, "dtype") and callable(item) and getattr(value, "ndim", None) == 0:
        return _plain(item())  # a NumPy scalar
    if isinstance(value, Mapping):
        pairs = dict(value)
        return {str(key): _plain(entry) for key, entry in pairs.items()}
    if isinstance(value, list | tuple | set | frozenset):
        return [_plain(entry) for entry in value]
    return str(value)


def nearest(name: str, candidates: Iterable[str]) -> str | None:
    """The candidate that is nearest to `name`, or None if no candidate is near (cutoff 0.6)."""
    matches = difflib.get_close_matches(name, list(candidates), n=1, cutoff=0.6)
    return matches[0] if matches else None
