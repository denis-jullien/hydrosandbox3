"""Export the lattice and the wake of a result to ParaView: two `.vtp` files and an `index.json`.

All coordinates in the files are in display axes (x forward, y port, z up), made by
`to_display`, as the mesh export (`hs.export.paraview`).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from hydrosandbox._checks import refused
from hydrosandbox._site import caller_site
from hydrosandbox.case.result import Result
from hydrosandbox.export.paraview import FRAME
from hydrosandbox.export.vtk import to_display, write_vtp


def result(result: Result, folder: str | Path) -> list[Path]:
    """Write the fields of the last step of `result` into `folder` and return the paths. Make
    the folder if needed.

    - `lattice.vtp`: one quad for each bound ring, on its four corners in the order of
      `Fields.corners`. Cell data: `gamma` (m^2/s), `part` (the index of the part of the ring in
      `Fields.part_names`).
    - `wake.vtp`: one quad for each wake ring. Cell data: `gamma`.
    - `index.json`: `{"frame": "display, z up", "files": ["lattice.vtp", "wake.vtp"]}`.

    The returned paths are in this order, `index.json` last.
    """
    site = caller_site()
    out = Path(folder)
    if out.exists() and not out.is_dir():
        raise refused("result export", f"{out} is not a folder", site, field="folder")
    out.mkdir(parents=True, exist_ok=True)
    fields = result.fields
    lattice, wake = out / "lattice.vtp", out / "wake.vtp"
    points, quads = _quads(fields.corners)
    write_vtp(lattice, points, quads, cell_data={"gamma": fields.gamma, "part": fields.ring_part})
    points, quads = _quads(fields.wake_corners)
    write_vtp(wake, points, quads, cell_data={"gamma": fields.wake_gamma})
    index = out / "index.json"
    document = {"frame": FRAME, "files": [lattice.name, wake.name]}
    index.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    return [lattice, wake, index]


def _quads(corners: NDArray[np.float64]) -> tuple[NDArray[np.float64], list[list[int]]]:
    """The points (4 for each ring, display axes) and one quad for each ring of `corners`
    (n, 4, 3)."""
    count = corners.shape[0]
    quads = np.arange(4 * count, dtype=np.int64).reshape(count, 4).tolist()
    return to_display(corners).reshape(-1, 3), quads
