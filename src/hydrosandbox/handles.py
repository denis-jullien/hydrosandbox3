"""Handles: the public keys of hydrosandbox.

A part makes the handles for what it owns. Code that reads a value uses its handle, not a string
and not an array position. A handle names its producer. It does not hold it.

Two handles of the same thing are equal, whatever unit and size they give. The producer declares
the unit and the size.

Text forms: a signal is `part.name`. A control, a quantity and a frame are `name`.
"""

from __future__ import annotations

from dataclasses import dataclass, field


def _checked(kind: str, name: str) -> None:
    if not isinstance(name, str) or not name or "." in name:
        raise ValueError(f"{kind} name {name!r} must not be empty and must not contain '.'")


@dataclass(frozen=True, slots=True)
class Signal:
    """A state or a signal of a part, by the part name and the signal name."""

    part: str
    name: str
    unit: str | None = field(default=None, compare=False)  # SI

    def __post_init__(self) -> None:
        _checked("part", self.part)
        _checked("signal", self.name)

    def __str__(self) -> str:
        return f"{self.part}.{self.name}"


@dataclass(frozen=True, slots=True)
class Control:
    """A control of the craft, by its name. The unit is the one that its readers expect."""

    name: str
    unit: str | None = field(default=None, compare=False)  # SI

    def __post_init__(self) -> None:
        _checked("control", self.name)

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True, slots=True)
class Quantity:
    """A quantity of the craft motion, by its name (see `hydrosandbox.flight`)."""

    name: str
    size: int = field(default=1, compare=False)
    unit: str | None = field(default=None, compare=False)  # SI

    def __post_init__(self) -> None:
        _checked("quantity", self.name)
        if self.size < 1:
            raise ValueError(f"quantity {self} must have size >= 1, got {self.size}")

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True, slots=True)
class Frame:
    """A reference frame, by its name."""

    name: str

    def __post_init__(self) -> None:
        _checked("frame", self.name)

    def __str__(self) -> str:
        return self.name


BODY: Frame = Frame("body")
"""The body frame: +x forward, +y starboard, +z down."""

Handle = Signal | Control | Quantity
