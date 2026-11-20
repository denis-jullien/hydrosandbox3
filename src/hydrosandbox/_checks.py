"""Checks of definition values, shared by the modules of the package. A private module: its
names are public inside the package only.

Each check raises with the owner, the field, the value and the declaration site.
"""

from __future__ import annotations

import math
import numbers
from collections.abc import Sequence
from typing import cast

import numpy as np

from hydrosandbox.errors import InvalidDefinition, LooksLikeDegrees, UnitMismatch
from hydrosandbox.handles import Signal
from hydrosandbox.units import angle_rad


def refused(owner: str, problem: str, site: str, **data: object) -> InvalidDefinition:
    return InvalidDefinition(
        f"{owner}: {problem}, declared at {site}", data={"owner": owner, **data, "site": site}
    )


def owner_text(kind: str, name: str) -> str:
    return f"{kind} {name!r}"


def check_name(kind: str, name: object, site: str) -> None:
    if not isinstance(name, str) or not name or "." in name:
        raise refused(
            kind, f"name {name!r} must not be empty and must not contain '.'", site, name=name
        )


def is_real(value: object) -> bool:
    """True for an `int`, a `float`, a NumPy real scalar or a 0-d NumPy array of an integer or
    a float type; False for a `bool`, a text and any other type."""
    if isinstance(value, np.ndarray):
        array = cast(np.ndarray[tuple[int, ...], np.dtype[np.generic]], value)
        return array.ndim == 0 and array.dtype.kind in "iuf"
    return isinstance(value, numbers.Real) and not isinstance(value, bool | np.bool_)


def check_real(owner: str, label: str, value: object, site: str) -> float:
    """`value` as a finite float. A `bool`, a text and any type that is not a real number are
    refused: `True` is not 1 kg and `"70"` is not 70 kg. A 0-d NumPy array of an integer or a
    float type is its element."""
    if not is_real(value):
        raise refused(
            owner,
            f"{label}={value!r} is a {type(value).__name__}, give a real number (int or float)",
            site,
            field=label,
        )
    number = float(cast(numbers.Real, value))  # a 0-d array converts as its element
    if not math.isfinite(number):
        raise refused(owner, f"{label}={value!r} is not a finite number", site, field=label)
    return number


def check_positive(owner: str, label: str, value: object, site: str) -> float:
    number = check_real(owner, label, value, site)
    if not number > 0.0:
        raise refused(owner, f"{label}={number:g} must be > 0", site, field=label, value=number)
    return number


def check_angle(owner: str, label: str, value: object, site: str) -> float:
    number = check_real(owner, label, value, site)
    try:
        return angle_rad(number, label)
    except LooksLikeDegrees as error:
        raise LooksLikeDegrees(
            f"{owner}: {error.message}, declared at {site}",
            data={"owner": owner, **error.data, "site": site},
        ) from None


def check_vec3(owner: str, label: str, value: object, site: str) -> tuple[float, float, float]:
    items = check_items(owner, label, value, 3, site)
    return (
        check_real(owner, label, items[0], site),
        check_real(owner, label, items[1], site),
        check_real(owner, label, items[2], site),
    )


def check_direction(owner: str, label: str, value: object, site: str) -> tuple[float, float, float]:
    vector = check_vec3(owner, label, value, site)
    if math.hypot(*vector) == 0.0:
        raise refused(owner, f"{label} is the zero vector", site, field=label)
    return vector


def check_items(
    owner: str, label: str, value: object, size: int | None, site: str
) -> tuple[object, ...]:
    if isinstance(value, str) or not isinstance(value, Sequence | np.ndarray):
        raise refused(owner, f"{label}={value!r} is not a sequence", site, field=label)
    items = tuple(value)
    if size is not None and len(items) != size:
        raise refused(
            owner, f"{label} has {len(items)} items, give {size}", site, field=label, size=size
        )
    return items


def check_range(owner: str, label: str, values: tuple[float, float], site: str) -> None:
    low, high = values
    if not low < high:
        raise refused(
            owner, f"{label}=({low:g}, {high:g}) must have low < high", site, field=label
        )


def check_type(owner: str, label: str, value: object, kind: type, site: str) -> None:
    if not isinstance(value, kind):
        raise refused(
            owner,
            f"{label} is {type(value).__name__}, give {kind.__name__}",
            site,
            field=label,
        )


def check_wired(reader: str, signal: object, expected: str, site: str) -> None:
    if not isinstance(signal, Signal):
        raise refused(
            reader, f"the input is {type(signal).__name__}, give a Signal", site, field="input"
        )
    if signal.unit != expected:
        given = signal.unit if signal.unit is not None else "no unit"
        raise UnitMismatch(
            f"{reader} reads {signal} in {given}, and expects {expected}, declared at {site}",
            data={
                "reader": reader,
                "signal": str(signal),
                "given": signal.unit,
                "expected": expected,
                "site": site,
            },
        )
