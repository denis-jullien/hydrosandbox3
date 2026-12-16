"""Export a mesh to ParaView: one set of `.vtp` files for each part and an `index.json`.

All coordinates and vectors in the files are in display axes (x forward, y port, z up), made by
`to_display`.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.export.vtk import to_display, write_vtp
from hydrosandbox.mesh.lattice import LatticeMesh
from hydrosandbox.mesh.loft import Loft
from hydrosandbox.mesh.mesh import Mesh

FRAME = "display, z up"
"""The value of `frame` in `index.json`."""


def paraview(mesh: Mesh, folder: str | Path) -> list[Path]:
    """Write the files of `mesh` into `folder` and return their paths. Make the folder if needed.

    For each part, in the order of the craft:

    - `lattice_<part>.vtp`: the panel quads on the lattice nodes. Cell data: `flap` (the mark of
      `LatticeMesh.flap`: -1, the index of the flap in `part.flaps`, or `len(part.flaps) + k` for
      the moving panel `k` of `part.panels`), `strip` (the span index), `chord_index`, `normal`.
    - `rings_<part>.vtp`: the vortex-ring quads on the ring nodes, a quarter panel aft. Cell data:
      `flap`, `strip`, `chord_index`.
    - `collocation_<part>.vtp`: the collocation points as vertex cells. Point data: `normal`,
      `flap`, `strip`, `chord_index`.
    - `loft_<part>.vtp`: the quads and the triangles of the loft, normals out of the part.

    A part with a loft and no lattice (a pod) has only the loft file. Last, `index.json`:
    `{"frame": "display, z up", "files": [...]}` with the names in the same order. The returned
    paths are in this order, `index.json` last.
    """
    site = caller_site()
    out = Path(folder)
    if out.exists() and not out.is_dir():
        raise refused("paraview export", f"{out} is not a folder", site, field="folder")
    names = [*mesh.lofts, *(name for name in mesh.lattices if name not in mesh.lofts)]
    for name in names:
        if not name or name in (".", "..") or any(c in name for c in "/\\\0"):
            raise refused(
                "paraview export",
                f"part name {name!r} cannot be part of a file name",
                site,
                field="part",
                part=name,
            )
    out.mkdir(parents=True, exist_ok=True)

    written: list[Path] = []
    for name in names:
        lat = mesh.lattices.get(name)
        if lat is not None:
            written += [_lattice(out, lat), _rings(out, lat), _collocation(out, lat)]
        loft = mesh.lofts.get(name)
        if loft is not None:
            written.append(_loft(out, loft))
    index = out / "index.json"
    document = {"frame": FRAME, "files": [path.name for path in written]}
    index.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return [*written, index]


def _grid_quads(lat: LatticeMesh) -> list[list[int]]:
    """One quad for each panel, strip by strip. The quad turns so that its normal by the
    right-hand rule is on the side of `lat.normals`."""
    n_span, n_chord = lat.flap.shape
    nodes = lat.nodes
    first = nodes[1:, 1:] - nodes[:-1, :-1]
    second = nodes[1:, :-1] - nodes[:-1, 1:]
    same = np.sum(np.cross(first, second) * lat.normals, axis=-1) >= 0.0
    row = n_chord + 1
    quads: list[list[int]] = []
    for i in range(n_span):
        for j in range(n_chord):
            a = i * row + j
            quad = [a, a + 1, a + 1 + row, a + row]
            quads.append(quad if same[i, j] else quad[::-1])
    return quads


def _indices(lat: LatticeMesh) -> dict[str, NDArray[np.int64]]:
    strip, chord_index = np.indices(lat.flap.shape, dtype=np.int64)
    return {"flap": lat.flap.ravel(), "strip": strip.ravel(), "chord_index": chord_index.ravel()}


def _lattice(out: Path, lat: LatticeMesh) -> Path:
    path = out / f"lattice_{lat.part}.vtp"
    data = {**_indices(lat), "normal": to_display(lat.normals).reshape(-1, 3)}
    write_vtp(path, to_display(lat.nodes).reshape(-1, 3), _grid_quads(lat), cell_data=data)
    return path


def _rings(out: Path, lat: LatticeMesh) -> Path:
    path = out / f"rings_{lat.part}.vtp"
    points = to_display(lat.ring_nodes).reshape(-1, 3)
    write_vtp(path, points, _grid_quads(lat), cell_data=_indices(lat))
    return path


def _collocation(out: Path, lat: LatticeMesh) -> Path:
    path = out / f"collocation_{lat.part}.vtp"
    data = {"normal": to_display(lat.normals).reshape(-1, 3), **_indices(lat)}
    write_vtp(path, to_display(lat.collocation).reshape(-1, 3), [], point_data=data, verts=True)
    return path


def _loft(out: Path, loft: Loft) -> Path:
    path = out / f"loft_{loft.part}.vtp"
    faces = loft.quads.tolist() + loft.tris.tolist()
    write_vtp(path, to_display(loft.points), faces)
    return path
