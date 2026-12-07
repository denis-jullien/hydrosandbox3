"""The view files of a case (spec 5.10): `views/field.vtp`, `views/streamlines.vtp`,
`views/wall.json` and `views/history.json`.

PyVista only computes here. It opens no window and makes no picture. It loads VTK, so it is
imported inside the functions only: `import hydrosandbox_cfd` stays light. The files stay in the
case folder, never in the repository.
"""

import json
import math
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import numpy as np
from numpy.typing import NDArray

from hydrosandbox_cfd import post
from hydrosandbox_cfd.case import SectionCase
from hydrosandbox_cfd.shape import hinge_point

if TYPE_CHECKING:
    import pyvista as pv  # pyright: ignore[reportMissingImports]

NEAR_BOX = (-1.0, 3.0, -1.5, 1.5)
"""The box of the field file: x_min, x_max, y_min, y_max, in chords."""
FIELDS = ("U", "p", "k", "omega", "nut")
"""The fields of the field file."""
SEED_X = -0.4
SEED_Y = (-0.12, 0.18)
SEEDS = 31
STREAM_LENGTH = 3.0
STREAM_STEP = 0.2
STREAM_STEPS = 20000
SAMPLES = 500
"""The most samples of a history in `history.json`."""
URANS_WINDOW = 0.1
"""The URANS window in c / U. It is the value of `run.URANS_WINDOW` (spec 5.4)."""
VIEW_DIR = "views"


def thin(n: int, limit: int = SAMPLES) -> NDArray[np.intp]:
    """The indices of `n` samples, thinned to at most `limit`. They are evenly spaced, rise
    strictly, and keep the first and the last sample."""
    if n <= limit:
        return np.arange(n, dtype=np.intp)
    idx = np.round(np.linspace(0, n - 1, limit)).astype(np.intp)
    return np.unique(idx)


def _mid_z(mesh: pv.DataSet) -> float:
    return 0.5 * (mesh.bounds[4] + mesh.bounds[5])


def near_field(mesh: pv.DataSet) -> pv.PolyData:
    """The mid-plane of `mesh` in z, cut to `NEAR_BOX`, with the point fields `FIELDS` (float32).

    Cell data is converted to point data when the mesh has no point data."""
    zc = _mid_z(mesh)
    # The conversion is on the 3-D mesh, before the slice: `cell_data_to_point_data` on the
    # slice, then `clip_box`, crashed VTK at random (measured 2026-12-07).
    if not all(name in mesh.point_data for name in FIELDS):
        mesh = cast("pv.DataSet", mesh.cell_data_to_point_data())
    plane = mesh.slice(normal="z", origin=(0.0, 0.0, zc))
    x0, x1, y0, y1 = NEAR_BOX
    near = plane.clip_box((x0, x1, y0, y1, zc - 1.0, zc + 1.0), invert=False, progress_bar=False)
    # A copy: `clear_data` frees the VTK arrays, and a view of them would point to freed memory.
    arrays = {name: np.array(near.point_data[name], dtype=np.float32) for name in FIELDS}
    near.clear_data()
    for name, values in arrays.items():
        near.point_data[name] = values
    return near


def streamlines(mesh: pv.DataSet) -> pv.PolyData:
    """The streamlines of U from `SEEDS` seeds on the line x = `SEED_X`, forward, at most
    `STREAM_LENGTH` long. The seeds lie in the mid-plane."""
    import pyvista as pv  # pyright: ignore[reportMissingImports]

    zc = _mid_z(mesh)
    source = pv.Line((SEED_X, SEED_Y[0], zc), (SEED_X, SEED_Y[1], zc), resolution=SEEDS - 1)
    return mesh.cell_data_to_point_data().streamlines_from_source(
        source, vectors="U", max_length=STREAM_LENGTH, initial_step_length=STREAM_STEP,
        max_steps=STREAM_STEPS, integration_direction="forward")


def read_mesh(folder: Path) -> pv.DataSet:
    """The internal mesh of the last time of the OpenFOAM case in `folder`. The reader needs
    the file `case.foam`; it is made when it is absent."""
    import pyvista as pv  # pyright: ignore[reportMissingImports]

    marker = Path(folder) / "case.foam"
    marker.touch()
    reader = pv.OpenFOAMReader(str(marker))
    reader.set_active_time_value(reader.time_values[-1])
    return cast("pv.DataSet", reader.read()["internalMesh"])


# ---------------------------------------------------------------- the JSON files


def _clean(value: Any) -> Any:
    """Make a value ready for JSON: arrays to lists, NaN and infinity to `null`."""
    if isinstance(value, np.ndarray):
        return _clean(value.tolist())
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _series(h: dict[str, NDArray], idx: NDArray[np.intp]) -> dict[str, list[float | None]]:
    return {k: _clean(np.asarray(v)[idx]) for k, v in h.items()}


def _history_file(folder: Path, case: SectionCase, urans: dict[str, Any] | None) -> dict[str, Any]:
    h = post.history(folder, case.alpha_deg, case.hinge)
    n = len(h["it"])
    out: dict[str, Any] = {
        "steady": {
            "samples": _series(h, thin(n)),
            "iterations": n,
            "window": {"first": float(h["it"][max(0, n - post.SPAN_WINDOW)]),
                       "last": float(h["it"][-1])},
        },
        "urans": None,
    }
    if urans is not None:
        u = post.history(folder / "urans", case.alpha_deg, case.hinge)
        t = u["it"]
        first = float(t[np.searchsorted(t, t[-1] - URANS_WINDOW, side="right")])
        out["urans"] = {
            "samples": _series(u, thin(len(t))),
            "steps": len(t),
            "window": {"first": first, "last": float(t[-1])},
        }
    return out


def _wall_file(run_dir: Path, case: SectionCase) -> dict[str, Any]:
    wall = post.wall_distribution(run_dir, case.alpha_deg)
    check = post.wall_check(run_dir, hinge_point(case.airfoil, case.hinge), case.alpha_deg,
                            case.hinge)
    side = {1.0: "upper", -1.0: "lower", 0.0: "base"}
    return _clean({
        "x": wall["x"],
        "y": wall["y"],
        "side": [side[float(s)] for s in wall["side"]],
        "cp": wall["cp"],
        "cf": wall["cf"],
        "reversed_x": check.reversed_x,
        "near_separation_x": check.near_separation_x,
    })


def write_views(folder: Path, case: SectionCase, steady: post.Steady,
                urans: dict[str, Any] | None) -> dict[str, str]:
    """Write the four view files of the case in `folder` into `folder/views` and give their
    names (relative to `folder`) by kind: `field`, `streamlines`, `wall`, `history`.

    The field, the streamlines and the wall come from the last time of the last run: the URANS
    run in `folder/urans` when `urans` is not `None`, else the steady run. The history holds the
    steady iterations and, for a URANS case, the URANS time series. `steady` is the steady
    class of the run; it is not used for the numbers."""
    del steady
    folder = Path(folder)
    run_dir = folder / "urans" if urans is not None else folder
    out_dir = folder / VIEW_DIR
    out_dir.mkdir(exist_ok=True)

    mesh = read_mesh(run_dir)
    near_field(mesh).save(out_dir / "field.vtp")
    streamlines(mesh).save(out_dir / "streamlines.vtp")
    (out_dir / "wall.json").write_text(json.dumps(_wall_file(run_dir, case)))
    (out_dir / "history.json").write_text(json.dumps(_history_file(folder, case, urans)))
    return {
        "field": f"{VIEW_DIR}/field.vtp",
        "streamlines": f"{VIEW_DIR}/streamlines.vtp",
        "wall": f"{VIEW_DIR}/wall.json",
        "history": f"{VIEW_DIR}/history.json",
    }
