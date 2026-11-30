"""The `scene`, `part` and `reference` messages: the records of the picture and the arrays of
each part and of each reference, as little-endian float32 and uint32 frames. Each number comes
from the core (`hs.export.scene`, `hs.export.mass_totals`, `hs.export.piece_scene`,
`hs.craft.reference`)."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

import hydrosandbox as hs
from hydrosandbox_studio.values import number, relative, vector


def scene_message(generation: int, scene: hs.export.Scene, hashes: Mapping[str, str],
                  craft: hs.craft.Craft) -> dict[str, Any]:
    """The `scene` message of the scene `scene` of the craft `craft`: the frames, the
    propellers, the mass, the point masses, the radars and the records of each part, with the
    hash of its `part` message, and the pieces (`pieces_of`). `end_faces` gives, for the first
    and the last end, the ranges `[start, stop)` of the triangles of `loft_triangles` that
    close it.

    `mass` has the rigid body (`Scene.body`) and the totals at zero joint angles
    (`hs.export.mass_totals`): the total mass, the total centre of gravity, the inertia about
    it, the principal axes (row `k` is the axis `k`) and the radius of gyration about each.
    A matrix is three rows of three numbers. Places are in body axes at zero joint angles."""
    body = scene.body
    total = hs.export.mass_totals(scene)
    return {
        "type": "scene", "generation": generation, "plan_is_display": scene.plan_is_display,
        "frames": [_frame(f) for f in scene.frames],
        "propellers": [_propeller(p) for p in scene.propellers],
        "mass": {"body": {"mass_kg": number(body.mass_kg), "cg_m": vector(body.cg_m),
                          "inertia_cg_kgm2": _matrix(body.inertia_cg_kgm2)},
                 "total": {"mass_kg": number(total.mass_kg), "cg_m": vector(total.cg_m),
                           "inertia_cg_kgm2": _matrix(total.inertia_cg_kgm2),
                           "axes": _matrix(total.axes), "gyration_m": vector(total.gyration_m)}},
        "point_masses": [_point_mass(m) for m in scene.point_masses],
        "radars": [_radar(r) for r in scene.radars],
        "parts": [{"name": p.name, "kind": p.kind, "frame": p.frame, "hash": hashes[p.name],
                   "end_faces": _end_faces(p),
                   "flaps": [{"signal": f.signal, "hinge_a": vector(f.hinge_a),
                              "hinge_b": vector(f.hinge_b), "eta": vector(f.eta)}
                             for f in p.flaps]} for p in scene.parts],
        "pieces": pieces_of(scene, craft)}


def pieces_of(scene: hs.export.Scene, craft: hs.craft.Craft) -> dict[str, Any]:
    """The pieces of the `scene` message, by the name of the `use` entry, in the order of
    `use`: the scene of the copy as written of each piece (`hs.export.piece_scene`), in the
    axes of the piece, with the written names: `offset_m` (the origin of the piece in body
    axes), `frames`, `point_masses`, `radars` and `propellers` (the records of the craft, one
    form for both), and `parts`: for each written name of a part, the final name of the part of
    the craft whose `part` message has its arrays (the arrays are not sent again; its flaps
    are in the record of that part, in body axes). `{}` for a craft with no piece."""
    out = {}
    for use in craft.placements:
        piece = hs.export.piece_scene(scene, craft, use)  # the one call of the server
        out[use] = {"offset_m": vector(piece.offset_m),
                    "frames": [_frame(f) for f in piece.frames],
                    "point_masses": [_point_mass(m) for m in piece.point_masses],
                    "radars": [_radar(r) for r in piece.radars],
                    "propellers": [_propeller(p) for p in piece.propellers],
                    "parts": {p.name: piece.final[p.name] for p in piece.parts}}
    return out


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


def _matrix(values: Any) -> list[list[float | None]]:
    """A (3, 3) matrix as three rows of three numbers (`vector` of each row)."""
    return [vector(row) for row in np.asarray(values, dtype=float).reshape(3, 3)]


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


def reference_message(spec: hs.reference.ReferenceSpec, reference: hs.reference.Reference,
                      folder: Path) -> tuple[dict[str, Any], list[bytes]]:
    """The `reference` message of a reference that was read, and its frames: `points` f4
    (n, 3) in body axes and metres, `triangles` u4 (m, 3). `file` is the path of the file from
    `folder` (the folder of the top file). `hash` is the key of the read (`Reference.key`): it
    changes when the file or an input of the read changes. The triangles of the group `k` are
    `first` to `first + count - 1`."""
    arrays: dict[str, NDArray[Any]] = {"points": _f4(reference.points),
                                       "triangles": _u4(reference.triangles)}
    groups = [{"name": g.name, "layer": list(g.layer),
               "colour": None if g.colour is None else list(g.colour), "visible": g.visible,
               "first": g.first, "count": g.count} for g in reference.groups]
    return ({"type": "reference", "name": spec.name, "file": relative(spec.file, folder),
             "hash": reference.key, "deflection_m": number(reference.deflection_m),
             "notes": list(reference.notes), "groups": groups, "arrays": listed(arrays)},
            frames_of(arrays))


def reference_error(spec: hs.reference.ReferenceSpec, error: Mapping[str, Any],
                    folder: Path) -> dict[str, Any]:
    """The `reference` message of a reference that could not be read. `error` is the error
    document of the job (`HsError.document()`): `hs.craft.reference` puts the place in the top
    file in its data (`file`, `line`, `column`); the message comes without that place at its
    start. An error with no place (the worker ended) has `file`, `line` and `column` null."""
    data = error.get("data")
    data = data if isinstance(data, Mapping) else {}
    message = str(error.get("message"))
    file = data.get("file")
    if isinstance(file, str):
        message = message.removeprefix(f"{file}:{data.get('line')}: ")
    return {"type": "reference", "name": spec.name, "file": relative(spec.file, folder),
            "error": {"kind": error.get("kind"), "message": message,
                      "file": relative(file, folder) if isinstance(file, str) else None,
                      "line": data.get("line"), "column": data.get("column")}}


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
