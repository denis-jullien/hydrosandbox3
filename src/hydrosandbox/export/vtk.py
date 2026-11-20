"""VTK XML PolyData files (`.vtp`), ASCII, with no dependency other than numpy.

`to_display` changes body axes (x forward, y starboard, z down) to display axes (x forward,
y port, z up). It is the only place where the axes change. A vector changes as a point.

`write_vtp` writes each number with the shortest text that reads back to the same float
(`repr`), so a reader gets the written values.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
from numpy.typing import ArrayLike, NDArray

from hydrosandbox._site import caller_site
from hydrosandbox.definition._checks import _refused  # pyright: ignore[reportPrivateUsage]

_DISPLAY = (1.0, -1.0, -1.0)
"""Body axes to display axes: (x, y, z) -> (x, -y, -z)."""


def to_display(points: ArrayLike) -> NDArray[np.float64]:
    """Points or vectors of shape (..., 3) in body axes, changed to display axes, z up.

    `(x, y, z) -> (x, -y, -z)`. The result is a new array.
    """
    values = np.asarray(points, dtype=np.float64)
    if values.ndim == 0 or values.shape[-1] != 3:
        raise _refused(
            "to_display",
            f"the array has shape {values.shape}, give shape (..., 3)",
            caller_site(),
            shape=list(values.shape),
        )
    return values * np.asarray(_DISPLAY)


def write_vtp(
    path: Path,
    points: ArrayLike,
    polys: Sequence[Sequence[int]],
    *,
    cell_data: Mapping[str, ArrayLike] | None = None,
    point_data: Mapping[str, ArrayLike] | None = None,
    verts: bool = False,
) -> None:
    """Write a VTK XML PolyData file, ASCII.

    - `points` (n, 3): finite numbers. The writer does not change the axes.
    - `polys`: one sequence of point indices for each polygon, 3 indices or more.
    - `verts=True`: each point is a vertex cell. Give no polys with it.
    - `cell_data`, `point_data`: arrays by name, one value or one row for each cell or point.
      A 1-D array has one component; an (m, k) array has k components. An integer array is
      written as Int64, the others as Float64.

    Raise `InvalidDefinition` for a value that the file cannot hold, with the name of the array.
    """
    site = caller_site()
    owner = f"vtp file {Path(path).name!r}"
    xyz = np.asarray(points, dtype=np.float64)
    if xyz.ndim != 2 or xyz.shape[1] != 3:
        raise _refused(owner, f"points have shape {xyz.shape}, give (n, 3)", site, field="points")
    _finite(owner, "points", xyz, site)
    count = xyz.shape[0]

    faces = [list(face) for face in polys]
    for number, face in enumerate(faces):
        if len(face) < 3 or not all(_is_index(v, count) for v in face):
            raise _refused(
                owner,
                f"polygon {number} is {face}: give 3 indices or more, each from 0 to {count - 1}",
                site,
                field="polys",
                polygon=number,
            )
    if verts and faces:
        raise _refused(owner, "verts=True takes no polys", site, field="verts")
    cells = count if verts else len(faces)

    piece = ET.Element(
        "Piece",
        NumberOfPoints=str(count),
        NumberOfVerts=str(count if verts else 0),
        NumberOfLines="0",
        NumberOfStrips="0",
        NumberOfPolys=str(len(faces)),
    )
    for tag, data, size, kind in (
        ("PointData", point_data, count, "point"),
        ("CellData", cell_data, cells, "cell"),
    ):
        block = ET.SubElement(piece, tag)
        for name, values in (data or {}).items():
            block.append(_named_array(owner, kind, name, values, size, site))
    ET.SubElement(piece, "Points").append(_array("Float64", xyz, components=3))
    if verts:
        _cells(piece, "Verts", [[v] for v in range(count)])
    _cells(piece, "Polys", faces)

    root = ET.Element(
        "VTKFile",
        type="PolyData",
        version="1.0",
        byte_order="LittleEndian",
        header_type="UInt64",
    )
    ET.SubElement(root, "PolyData").append(piece)
    ET.indent(root)
    ET.ElementTree(root).write(Path(path), encoding="utf-8", xml_declaration=True)


def _is_index(value: object, count: int) -> bool:
    return (
        isinstance(value, int | np.integer)
        and not isinstance(value, bool)
        and (0 <= int(value) < count)
    )


def _finite(owner: str, name: str, values: NDArray[np.generic], site: str) -> None:
    if values.dtype.kind == "f" and not np.all(np.isfinite(values)):
        raise _refused(owner, f"array {name!r} has a value that is not finite", site, field=name)


def _named_array(
    owner: str, kind: str, name: str, values: ArrayLike, size: int, site: str
) -> ET.Element:
    array = np.asarray(values)
    if array.dtype.kind == "b":
        array = array.astype(np.int64)
    elif array.dtype.kind not in "iuf":
        array = np.asarray(values, dtype=np.float64)
    if array.ndim not in (1, 2) or array.shape[0] != size or 0 in array.shape[1:]:
        raise _refused(
            owner,
            f"{kind} data {name!r} has shape {array.shape}, give {size} {kind} values "
            f"(shape ({size},) or ({size}, k))",
            site,
            field=name,
            shape=list(array.shape),
            size=size,
        )
    _finite(owner, name, array, site)
    integer = array.dtype.kind in "iu"
    components = 1 if array.ndim == 1 else array.shape[1]
    element = _array("Int64" if integer else "Float64", array, components=components)
    element.set("Name", name)
    return element


def _array(kind: str, values: NDArray[np.generic], *, components: int) -> ET.Element:
    element = ET.Element("DataArray", type=kind, format="ascii")
    element.set("NumberOfComponents", str(components))
    element.text = _text(kind, values)
    return element


def _text(kind: str, values: NDArray[np.generic]) -> str:
    flat = values.ravel().tolist()
    if kind == "Int64":
        return " ".join(str(int(v)) for v in flat)
    return " ".join(repr(float(v)) for v in flat)


def _cells(piece: ET.Element, tag: str, faces: list[list[int]]) -> None:
    connectivity = np.array([int(v) for face in faces for v in face], dtype=np.int64)
    offsets = np.cumsum([len(face) for face in faces], dtype=np.int64)
    block = ET.SubElement(piece, tag)
    for name, values in (("connectivity", connectivity), ("offsets", offsets)):
        element = ET.Element("DataArray", type="Int64", Name=name, format="ascii")
        element.text = _text("Int64", values)
        block.append(element)
