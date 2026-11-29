"""The `scene` message and the `part` messages: the records of the picture and the arrays of
each part, as little-endian float32 and uint32 frames. Each number comes from the core
(`hs.export.scene`)."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox_studio.values import number, vector


def scene_message(generation: int, scene: hs.export.Scene,
                  hashes: Mapping[str, str]) -> dict[str, Any]:
    """The `scene` message: the frames, the propellers and the records of each part, with the
    hash of its `part` message. `end_faces` gives, for the first and the last end, the ranges
    `[start, stop)` of the triangles of `loft_triangles` that close it."""
    return {
        "type": "scene", "generation": generation, "plan_is_display": scene.plan_is_display,
        "frames": [{"name": f.name, "parent": f.parent, "kind": f.kind, "pivot": vector(f.pivot),
                    "axis": None if f.axis is None else vector(f.axis),
                    "limits_rad": None if f.limits_rad is None else vector(f.limits_rad),
                    "signal": f.signal} for f in scene.frames],
        "propellers": [{"name": p.name, "centre_m": vector(p.centre_m), "axis": vector(p.axis),
                        "diameter_m": number(p.diameter_m), "frame": p.frame}
                       for p in scene.propellers],
        "parts": [{"name": p.name, "kind": p.kind, "frame": p.frame, "hash": hashes[p.name],
                   "end_faces": _end_faces(p),
                   "flaps": [{"signal": f.signal, "hinge_a": vector(f.hinge_a),
                              "hinge_b": vector(f.hinge_b), "eta": vector(f.eta)}
                             for f in p.flaps]} for p in scene.parts]}


def _end_faces(part: hs.export.PartScene) -> list[list[list[int]]]:
    first = len(part.loft_tris)  # the triangles of the quads come after those of the loft
    ends = []
    for tris, quads in zip(part.end_faces, part.end_quads, strict=True):
        ranges = [[tris.start, tris.stop]] if len(tris) else []
        if len(quads):
            ranges.append([first + 2 * quads.start, first + 2 * quads.stop])
        ends.append(ranges)
    return ends


def part_message(part: hs.export.PartScene) -> tuple[dict[str, Any], list[bytes]]:
    """The `part` message and its frames. `loft_triangles` holds the triangles of the loft,
    then each quad `(a, b, c, d)` as `(a, b, c)` and `(a, c, d)`, with the winding of the quad.
    `outline_points` holds the outline of each station one after the other; outline `j` is the
    rows `outline_starts[j]` to `outline_starts[j + 1]`. A pod has no `lattice_corners`. The
    hash is the SHA-256 of the frames, 16 hex digits."""
    quads = np.asarray(part.loft_quads).reshape(-1, 4)
    triangles = np.concatenate([np.asarray(part.loft_tris).reshape(-1, 3),
                                np.stack([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]],
                                         axis=1).reshape(-1, 3)])
    arrays: dict[str, NDArray[Any]] = {"loft_points": _f4(part.loft_points),
                                       "loft_triangles": _u4(triangles),
                                       "loft_station": _u4(part.loft_station)}
    if part.lattice_corners is not None:
        arrays["lattice_corners"] = _f4(part.lattice_corners)
    sizes = [len(outline) for outline in part.outlines]
    arrays["outline_points"] = _f4(np.concatenate(part.outlines) if sizes
                                   else np.zeros((0, 3)))
    arrays["outline_starts"] = _u4(np.concatenate([[0], np.cumsum(sizes, dtype=np.int64)]))
    frames = frames_of(arrays)
    digest = hashlib.sha256()
    for frame in frames:
        digest.update(frame)
    return ({"type": "part", "name": part.name, "hash": digest.hexdigest()[:16],
             "arrays": listed(arrays)}, frames)


def listed(arrays: Mapping[str, NDArray[Any]]) -> list[dict[str, Any]]:
    """The `arrays` field of a message: `name`, `dtype` (`f4` or `u4`) and `shape`, in the
    order of the frames."""
    return [{"name": name, "dtype": f"{array.dtype.kind}{array.dtype.itemsize}",
             "shape": list(array.shape)} for name, array in arrays.items()]


def frames_of(arrays: Mapping[str, NDArray[Any]]) -> list[bytes]:
    """The binary frame of each array: its raw little-endian bytes in C order."""
    return [np.ascontiguousarray(array, dtype=array.dtype.newbyteorder("<")).tobytes()
            for array in arrays.values()]


def _f4(values: Any) -> NDArray[np.float32]:
    return np.ascontiguousarray(values, dtype="<f4")


def _u4(values: Any) -> NDArray[np.uint32]:
    array = np.asarray(values)
    if array.size and (array.min() < 0 or array.max() >= 2**32):
        raise ValueError(f"an index array has values out of uint32: {array.min()} to "
                         f"{array.max()}")
    return np.ascontiguousarray(array, dtype="<u4")
