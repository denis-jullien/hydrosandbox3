"""In the worker process: the `scene`, `part`, `lattice` and `reference` messages. The records
of the picture and the arrays of each part, of each lattice and of each reference read, as
little-endian float32 and uint32 frames. Each number comes from the core
(`hs.export.shape_scene`, `hs.export.mass_totals`, the layout of a mesh,
`hs.reference.read`)."""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from typing import Any

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox.solver.layout import layout

Vector = list[float | None]


def scene_message(picture: int, scene: hs.export.ShapeScene) -> dict[str, Any]:
    """The `scene` message of the picture `picture`: the frames, the propellers, the mass, the
    point masses, the radars and the record of each part, with the digest of its `part` message
    (the id of the drawn part, `ShapeScene.part_ids`). `end_faces` gives, for the first and the
    last end, the ranges `[start, stop)` of the rows of `loft_triangles` that close it.

    `mass` has the rigid body (`ShapeScene.body`) and the totals at zero joint angles
    (`hs.export.mass_totals`): the total mass, the total centre of gravity, the inertia about
    it, the principal axes (row `k` is the axis `k`) and the radius of gyration about each.
    A matrix is three rows of three numbers. Places are in body axes at zero joint angles.
    Each flap has the name of the flap of the craft (its thing is `flaps.<name>`): the flaps of
    a part come in the order of the flaps of the foil. A moving panel is a flap of the message
    with the name of the panel, after the flaps of its foil (`hs.export.PartScene.flaps`): its
    hinge line is its pivot line."""
    body = scene.body
    total = hs.export.mass_totals(scene)
    names = {part.name: [thing.name for thing in (*part.flaps, *part.panels)]
             for part in scene.craft.parts if isinstance(part, hs.Foil)}
    return {
        "type": "scene", "picture": picture, "solve_is_display": bool(scene.solve_is_display),
        "frames": [_frame(f) for f in scene.frames],
        "propellers": [_propeller(p) for p in scene.propellers],
        "mass": {"body": {"mass_kg": number(body.mass_kg), "cg_m": vector(body.cg_m),
                          "inertia_cg_kgm2": matrix(body.inertia_cg_kgm2)},
                 "total": {"mass_kg": number(total.mass_kg), "cg_m": vector(total.cg_m),
                           "inertia_cg_kgm2": matrix(total.inertia_cg_kgm2),
                           "axes": matrix(total.axes), "gyration_m": vector(total.gyration_m)}},
        "point_masses": [_point_mass(m) for m in scene.point_masses],
        "radars": [_radar(r) for r in scene.radars],
        "parts": [{"name": p.name, "kind": p.kind, "frame": p.frame,
                   "digest": scene.part_ids[p.name], "end_faces": _end_faces(p),
                   "flaps": [{"name": name, "signal": f.signal, "hinge_a": vector(f.hinge_a),
                              "hinge_b": vector(f.hinge_b), "eta": vector(f.eta)}
                             for name, f in zip(names.get(p.name, []), p.flaps, strict=True)]}
                  for p in scene.parts]}


def part_message(part: hs.export.PartScene, digest: str) -> tuple[dict[str, Any], list[bytes]]:
    """The `part` message of `part` and its frames. `loft_triangles` holds the triangles of the
    loft, then each quad `(a, b, c, d)` as `(a, b, c)` and `(a, c, d)`, with the winding of the
    quad. `outline_points` holds the outline of each station one after the other; outline `j`
    is the rows `outline_starts[j]` to `outline_starts[j + 1]`. `digest`: the id of the drawn
    part."""
    quads = np.asarray(part.loft_quads).reshape(-1, 4)
    triangles = np.concatenate([np.asarray(part.loft_tris).reshape(-1, 3),
                                np.stack([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]],
                                         axis=1).reshape(-1, 3)])
    sizes = [len(outline) for outline in part.outlines]
    arrays: dict[str, NDArray[Any]] = {
        "loft_points": _f4(part.loft_points), "loft_triangles": _u4(triangles),
        "loft_station": _u4(part.loft_station),
        "outline_points": _f4(np.concatenate(part.outlines) if sizes else np.zeros((0, 3))),
        "outline_starts": _u4(np.concatenate([[0], np.cumsum(sizes, dtype=np.int64)]))}
    return ({"type": "part", "name": part.name, "digest": digest, "arrays": listed(arrays)},
            frames_of(arrays))


def lattice_messages(craft: hs.Craft,
                     mesh: hs.Mesh) -> list[tuple[dict[str, Any], list[bytes]]]:
    """The `lattice` message of each lifting part of `mesh` and its frame, in the order of the
    layout: `lattice_corners` (rings, 4, 3), the four corners of each ring of the part in the
    layout of the mesh (`solver.layout.layout`), body axes at zero joint angles. `digest`: the
    SHA-256 of the bytes of the frame (a moved junction changes the lattice of a part whose
    loft did not change)."""
    lay = layout(craft, mesh)
    made = []
    for index, name in enumerate(lay.part_names):
        arrays = {"lattice_corners": _f4(lay.corners[np.flatnonzero(lay.ring_part == index)])}
        frames = frames_of(arrays)
        made.append(({"type": "lattice", "name": name,
                      "digest": hashlib.sha256(frames[0]).hexdigest()[:16],
                      "arrays": listed(arrays)}, frames))
    return made


def reference_message(read: hs.reference.ReferenceMesh,
                      file: str) -> tuple[dict[str, Any], list[bytes]]:
    """The `reference` message of the read `read` of the reference file `file` (its path from
    the folder of the craft file) and its frames: `points` f4 (n, 3) and `triangles` u4 (m, 3),
    body axes, metres. `digest`: the key of the read (`hs.reference.key`)."""
    arrays: dict[str, NDArray[Any]] = {"points": _f4(read.points),
                                       "triangles": _u4(read.triangles)}
    return ({"type": "reference", "name": read.name, "file": file, "digest": read.key,
             "deflection_m": number(read.deflection_m), "notes": list(read.notes),
             "groups": [{"name": group.name, "layer": list(group.layer),
                         "colour": None if group.colour is None else list(group.colour),
                         "visible": group.visible, "first": group.first, "count": group.count}
                        for group in read.groups],
             "arrays": listed(arrays)}, frames_of(arrays))


def number(value: Any) -> float | None:
    """A finite number as a float; None for None, NaN and infinity."""
    if value is None:
        return None
    result = float(value)
    return result if math.isfinite(result) else None


def vector(values: Any) -> Vector:
    """The numbers of an array or a tuple (`number` of each)."""
    return [number(value) for value in np.asarray(values, dtype=float).reshape(-1)]


def matrix(values: Any) -> list[Vector]:
    """A (3, 3) matrix as three rows of three numbers (`vector` of each row)."""
    return [vector(row) for row in np.asarray(values, dtype=float).reshape(3, 3)]


def listed(arrays: Mapping[str, NDArray[Any]]) -> list[dict[str, Any]]:
    """The `arrays` field of a message: `name`, `dtype` (`f4` or `u4`) and `shape`, in the
    order of the frames."""
    return [{"name": name, "dtype": f"{array.dtype.kind}{array.dtype.itemsize}",
             "shape": [int(size) for size in array.shape]} for name, array in arrays.items()]


def frames_of(arrays: Mapping[str, NDArray[Any]]) -> list[bytes]:
    """The binary frame of each array: its raw little-endian bytes in C order."""
    return [np.ascontiguousarray(array, dtype=array.dtype.newbyteorder("<")).tobytes()
            for array in arrays.values()]


def _frame(f: hs.export.FrameScene) -> dict[str, Any]:
    return {"name": f.name, "parent": f.parent, "kind": f.kind, "pivot": vector(f.pivot),
            "axis": None if f.axis is None else vector(f.axis),
            "limits_rad": None if f.limits_rad is None else vector(f.limits_rad),
            "signal": f.signal}


def _propeller(p: hs.export.PropellerScene) -> dict[str, Any]:
    return {"name": p.name, "centre_m": vector(p.centre_m), "axis": vector(p.axis),
            "diameter_m": number(p.diameter_m), "frame": p.frame, "signal": p.signal}


def _point_mass(m: hs.export.PointMassScene) -> dict[str, Any]:
    return {"name": m.name, "mass_kg": number(m.mass_kg), "position_m": vector(m.position_m),
            "frame": m.frame}


def _radar(r: hs.export.RadarScene) -> dict[str, Any]:
    return {"name": r.name, "position_m": vector(r.position_m),
            "boresight": vector(r.boresight), "frame": r.frame}


def _end_faces(part: hs.export.PartScene) -> list[list[list[int]]]:
    first = len(part.loft_tris)  # the triangles of the quads come after those of the loft
    ends: list[list[list[int]]] = []
    for tris, quads in zip(part.end_faces, part.end_quads, strict=True):
        ranges = [[tris.start, tris.stop]] if len(tris) else []
        if len(quads):
            ranges.append([first + 2 * quads.start, first + 2 * quads.stop])
        ends.append(ranges)
    return ends


def _f4(values: Any) -> NDArray[np.float32]:
    return np.ascontiguousarray(values, dtype="<f4")


def _u4(values: Any) -> NDArray[np.uint32]:
    array = np.asarray(values)
    if array.size and (array.min() < 0 or array.max() >= 2**32):
        raise ValueError(f"an index array has values out of uint32: {array.min()} to "
                         f"{array.max()}")
    return np.ascontiguousarray(array, dtype="<u4")
