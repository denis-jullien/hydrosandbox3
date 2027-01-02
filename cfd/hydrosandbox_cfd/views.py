"""The view files of a case (spec 5.10): `views/field.vtp`, `views/streamlines.vtp`,
`views/wall.json` and `views/history.json`.

PyVista only computes here. It opens no window and makes no picture. It loads VTK, so it is
imported inside the functions only: `import hydrosandbox_cfd` stays light. The files stay in the
case folder, never in the repository.
"""

import json
import math
import os
import re
import subprocess
import sys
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
"""The fields of the field file, for the turbulence model SST."""
MODEL_FIELDS = ("nuTilda", "gammaInt", "ReThetat")
"""The fields of the field file that only another turbulence model has."""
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
    """The mid-plane of `mesh` in z, cut to `NEAR_BOX`, with the point fields of `FIELDS` and
    `MODEL_FIELDS` that `mesh` has (float32).

    Cell data is converted to point data when the mesh has no point data."""
    zc = _mid_z(mesh)
    # The conversion is on the 3-D mesh, before the slice: `cell_data_to_point_data` on the
    # slice, then `clip_box`, crashed VTK at random (measured 2026-12-07).
    have = {*mesh.point_data.keys(), *mesh.cell_data.keys()}
    names = [name for name in (*FIELDS, *MODEL_FIELDS) if name in have]
    if not all(name in mesh.point_data for name in names):
        mesh = cast("pv.DataSet", mesh.cell_data_to_point_data())
    plane = mesh.slice(normal="z", origin=(0.0, 0.0, zc))
    x0, x1, y0, y1 = NEAR_BOX
    near = plane.clip_box((x0, x1, y0, y1, zc - 1.0, zc + 1.0), invert=False, progress_bar=False)
    # A copy: `clear_data` frees the VTK arrays, and a view of them would point to freed memory.
    arrays = {name: np.array(near.point_data[name], dtype=np.float32) for name in names}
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


def _history_file(folder: Path, run_dir: Path, alpha_deg: float, hinge: float) -> dict[str, Any]:
    h = post.history(folder, alpha_deg, hinge)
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
    if run_dir != folder:  # the last run is the URANS run
        u = post.history(run_dir, alpha_deg, hinge)
        t = u["it"]
        first = float(t[np.searchsorted(t, t[-1] - URANS_WINDOW, side="right")])
        out["urans"] = {
            "samples": _series(u, thin(len(t))),
            "steps": len(t),
            "window": {"first": first, "last": float(t[-1])},
        }
    return out


def _wall_file(run_dir: Path, alpha_deg: float, hinge: float,
               hinge_xy: tuple[float, float]) -> dict[str, Any]:
    wall = post.wall_distribution(run_dir, alpha_deg)
    check = post.wall_check(run_dir, hinge_xy, alpha_deg, hinge)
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


def write_views(folder: Path, run_dir: Path, alpha_deg: float, hinge: float,
                hinge_xy: tuple[float, float]) -> dict[str, str]:
    """Write the four view files of the case in `folder` into `folder/views` and give their
    names (relative to `folder`) by kind: `field`, `streamlines`, `wall`, `history`.

    The field, the streamlines and the wall come from the last time of `run_dir`: the run that
    gave the result (`folder`, or `folder/urans`). The history holds the steady iterations
    and, when `run_dir` is not `folder`, the URANS time series."""
    folder, run_dir = Path(folder), Path(run_dir)
    out_dir = folder / VIEW_DIR
    out_dir.mkdir(exist_ok=True)

    mesh = read_mesh(run_dir)
    near_field(mesh).save(out_dir / "field.vtp")
    streamlines(mesh).save(out_dir / "streamlines.vtp")
    (out_dir / "wall.json").write_text(
        json.dumps(_wall_file(run_dir, alpha_deg, hinge, hinge_xy)))
    (out_dir / "history.json").write_text(
        json.dumps(_history_file(folder, run_dir, alpha_deg, hinge)))
    return {
        "field": f"{VIEW_DIR}/field.vtp",
        "streamlines": f"{VIEW_DIR}/streamlines.vtp",
        "wall": f"{VIEW_DIR}/wall.json",
        "history": f"{VIEW_DIR}/history.json",
    }


# ---------------------------------------------------------------- the child process

CHILD = [sys.executable, "-m", "hydrosandbox_cfd.views"]
"""The command of the child process that writes the views."""
TIMEOUT_S = 300.0
"""The time limit of the child process, in seconds."""


def run_views(folder: Path, run_dir: Path, case: SectionCase,
              timeout: float = TIMEOUT_S) -> tuple[dict[str, str], str | None]:
    """Write the views in a child process, so that a VTK crash cannot kill the runner.

    Give the view names and `None`, or an empty dict and a short reason when the child fails
    (a non-zero exit, a signal, a timeout, or a last output line that is not a JSON dict). The
    reason holds no text of the child but the name of its exception, so that no path goes into
    the result; the full error output of a failed child is in `views/child.log`."""
    args = json.dumps({"folder": str(folder), "run_dir": str(run_dir),
                       "alpha_deg": case.alpha_deg, "hinge": case.hinge,
                       "hinge_xy": hinge_point(case.airfoil, case.hinge)})
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    try:
        done = subprocess.run([*CHILD, args], env=env, capture_output=True, text=True,
                              timeout=timeout, check=False, start_new_session=True)
    except subprocess.TimeoutExpired:
        return {}, f"views not written: timeout after {timeout:g} s"
    if done.returncode != 0:
        _keep_log(folder, done.stderr)
        if done.returncode < 0:
            reason = f"signal {-done.returncode}"
        else:
            lines = done.stderr.strip().splitlines()
            name = ERROR_NAME.match(lines[-1]) if lines else None
            reason = f"exit code {done.returncode}" + (f" ({name.group(1)})" if name else "")
        return {}, f"views not written: {reason}"
    try:
        names = json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        names = None
    if not isinstance(names, dict):
        _keep_log(folder, done.stdout + done.stderr)
        return {}, "views not written: bad output"
    return names, None


ERROR_NAME = re.compile(r"([A-Za-z_][\w.]*)(?::|$)")
"""The name of the exception on the last error line of the child."""


def _keep_log(folder: Path, text: str) -> None:
    """Keep the output of a failed child in `views/child.log` (no error if it cannot)."""
    try:
        (folder / VIEW_DIR).mkdir(parents=True, exist_ok=True)
        (folder / VIEW_DIR / "child.log").write_text(text)
    except OSError:
        pass


def main() -> None:
    """The entry of the child process: the one argument is a JSON text; the last line of the
    output is the dict of the view names."""
    a = json.loads(sys.argv[1])
    names = write_views(Path(a["folder"]), Path(a["run_dir"]), a["alpha_deg"], a["hinge"],
                        (a["hinge_xy"][0], a["hinge_xy"][1]))
    print(json.dumps(names))


if __name__ == "__main__":
    main()
