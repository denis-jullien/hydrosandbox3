"""Errors of hydrosandbox.

Each error has a kind, a text message and a data dictionary. A program reads the data. A person
reads the message. The kind is the class name.
"""

from __future__ import annotations

import difflib
from collections.abc import Iterable


class HsError(Exception):
    """The base of all hydrosandbox errors. It holds a message and a data dictionary."""

    def __init__(self, message: str, *, data: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message: str = message
        self.data: dict[str, object] = dict(data) if data is not None else {}

    @property
    def kind(self) -> str:
        """The name of the error class."""
        return type(self).__name__

    def document(self) -> dict[str, object]:
        """The error as a plain dictionary: kind, message and data."""
        return {"kind": self.kind, "message": self.message, "data": self.data}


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


def nearest(name: str, candidates: Iterable[str]) -> str | None:
    """The candidate that is nearest to `name`, or None if no candidate is near (cutoff 0.6)."""
    matches = difflib.get_close_matches(name, list(candidates), n=1, cutoff=0.6)
    return matches[0] if matches else None
