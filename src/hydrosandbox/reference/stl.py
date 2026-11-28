"""Read an STL file (text or binary) with numpy, for display and for a measure. No physics.

`read(path, budget)` gives the welded points in the unit and the axes of the file, the
triangles and the name of the one group of the file.

- Text or binary. The word `solid` at the start does not decide: a binary STL can start with
  it. A file whose size is 84 + 50 * (the count in its header) bytes is binary; another file
  that starts with `solid` is text; any other file is refused.
- The count comes first. A binary STL has its count in the header; for a text STL a first pass
  counts the `facet` lines. A count over the budget raises `OverBudget` before the arrays are
  made.
- Welded. Two corners are one point when their three coordinates are equal, as read from the
  file: the float32 values of a binary STL, the parsed values of a text STL (so `1` and `1.0`
  are equal, and `-0.0` and `0.0` are equal). No tolerance: two corners that differ by one bit
  are two points. The points are in the order of their first corner in the file.
- The group is named by the `solid` line of a text STL when it gives a name, else by the stem
  of the file. A text STL with more than one `solid` block gives one group too (the first
  name).
- An error is an `InvalidDefinition` with the path of the file in its data (`file`), and the
  line for a text STL (`line`): a file cut short, a file with no triangle, a coordinate that is
  not a finite number, a binary STL whose size does not fit its count.
"""

from __future__ import annotations

import struct
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

import numpy as np
from numpy.typing import NDArray

from hydrosandbox.errors import InvalidDefinition, OverBudget

__all__ = ["read"]

_HEADER_BYTES = 80
_COUNT_BYTES = 4
_TRIANGLE_BYTES = 50
_BINARY = np.dtype([("normal", "<f4", (3,)), ("corners", "<f4", (3, 3)), ("attribute", "<u2")])


def _error(path: Path, problem: str, **data: object) -> InvalidDefinition:
    return InvalidDefinition(f"STL file {path}: {problem}", data={"file": str(path), **data})


def _over(path: Path, count: int, budget: int) -> OverBudget:
    return OverBudget(
        f"STL file {path}: {count} triangles, more than the budget of {budget}. Make the "
        "reference smaller: give a file with fewer triangles (decimate the mesh in its tool)",
        data={"count": count, "budget": budget, "file": str(path)})


def read(path: Path, budget: int) -> tuple[NDArray[np.float64], NDArray[np.int64], str]:
    """The points (n, 3) (welded, unit and axes of the file), the triangles (m, 3) and the name
    of the group of an STL file (module docstring)."""
    size = path.stat().st_size
    with open(path, "rb") as handle:
        head = handle.read(_HEADER_BYTES + _COUNT_BYTES)
    count = None
    if len(head) == _HEADER_BYTES + _COUNT_BYTES:
        (count,) = struct.unpack("<I", head[_HEADER_BYTES:])
        if size == _HEADER_BYTES + _COUNT_BYTES + _TRIANGLE_BYTES * count:
            if count == 0:
                raise _error(path, "a binary STL with no triangle")
            if count > budget:
                raise _over(path, count, budget)
            return (*_welded(path, _binary_vertices(path, count)), path.stem)
    if head.lstrip().startswith(b"solid") and b"\x00" not in head:
        corners, name = _text(path, budget, count)
        return (*_welded(path, corners), name or path.stem)
    if count is None:
        raise _error(path, f"{size} bytes: too short for a binary STL, and not a text STL "
                           "(it does not start with 'solid')")
    raise _error(path, _size_problem(size, count))


def _size_problem(size: int, count: int) -> str:
    need = _HEADER_BYTES + _COUNT_BYTES + _TRIANGLE_BYTES * count
    return (f"not a text STL, and as a binary STL its header gives {count} triangles, which "
            f"need {need} bytes; the file has {size} bytes (a file cut short, or not an STL)")


def _binary_vertices(path: Path, count: int) -> NDArray[np.float32]:
    """The corners (3 count, 3) of a binary STL, float32 as in the file."""
    records = np.fromfile(path, dtype=_BINARY, count=count, offset=_HEADER_BYTES + _COUNT_BYTES)
    return records["corners"].reshape(-1, 3)


def _text(path: Path, budget: int, count: int | None) -> tuple[NDArray[np.float64], str]:
    """The corners (3 m, 3) and the solid name of a text STL. A first pass counts the facets
    (and refuses a byte 0: the file is binary data); the second makes the arrays."""
    facets = 0
    with open(path, "rb") as handle:
        for raw in handle:
            if b"\x00" in raw:
                raise _error(path, "it starts with 'solid' but holds binary data; "
                             + ("as a binary STL its size does not fit: "
                                + _size_problem(path.stat().st_size, count)
                                if count is not None else "it is not a text STL"))
            words = raw.split(None, 1)
            if words and words[0].lower() == b"facet":
                facets += 1
    if facets > budget:
        raise _over(path, facets, budget)
    if facets == 0:
        raise _error(path, "a text STL with no triangle (no 'facet' line)")
    return _text_vertices(path, facets)


_NEXT: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "solid": ("facet", "endsolid"), "facet": ("outer",), "outer": ("vertex",),
    "endloop": ("endfacet",), "endfacet": ("facet", "endsolid"), "endsolid": ("solid",)})
"""The words that can follow each word of a text STL (`vertex` is counted: below)."""


def _text_vertices(path: Path, facets: int) -> tuple[NDArray[np.float64], str]:
    """The second pass of a text STL: check the order of the words and parse the corners."""
    values: list[str] = []
    name: str | None = None
    last, corners, line_number = "endsolid", 0, 0  # before the first `solid`
    with open(path, encoding="latin-1") as handle:
        for line_number, line in enumerate(handle, start=1):
            words = line.split()
            if not words:
                continue
            word = words[0].lower()
            allowed = ("vertex",) if last == "vertex" and corners < 3 else (
                ("endloop",) if last == "vertex" else _NEXT[last])
            if word not in allowed:
                raise _error(path, f"line {line_number}: {word!r} where the file needs "
                                   f"{' or '.join(map(repr, allowed))}", line=line_number)
            if word == "solid":
                given = line.split(None, 1)
                if name is None:
                    name = given[1].strip() if len(given) > 1 else ""
            elif word == "facet":
                corners = 0
            elif word == "vertex":
                if len(words) != 4:
                    raise _error(path, f"line {line_number}: a vertex needs 3 numbers, it has "
                                       f"{len(words) - 1}", line=line_number)
                for text in words[1:]:
                    try:
                        float(text)
                    except ValueError:
                        raise _error(path, f"line {line_number}: {text!r} is not a number",
                                     line=line_number) from None
                values += words[1:]
                corners += 1
            last = word
    if last != "endsolid":
        raise _error(path, f"the file is cut short: it ends at line {line_number}, after "
                           f"{last!r}, with no 'endsolid'", line=line_number)
    found = np.array(values, dtype=float).reshape(-1, 3)
    if len(found) != 3 * facets:
        raise _error(path, f"{len(found) // 3} facets read, {facets} 'facet' lines counted")
    return found, name or ""


def _welded(path: Path, corners: NDArray[np.float32] | NDArray[np.float64]
            ) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    """Points and triangles from the corners (3 m, 3): equal corners are one point."""
    finite = np.isfinite(corners).all(axis=1)
    if not finite.all():
        triangle = int(np.flatnonzero(~finite)[0] // 3)
        raise _error(path, f"triangle {triangle + 1} has a coordinate that is not a finite "
                           "number", triangle=triangle)
    points, first, inverse = np.unique(corners, axis=0, return_index=True, return_inverse=True)
    order = np.argsort(first)  # the points in the order of their first corner in the file
    rank = np.empty(len(order), dtype=np.int64)
    rank[order] = np.arange(len(order))
    return points[order].astype(np.float64), rank[inverse.reshape(-1)].reshape(-1, 3)
