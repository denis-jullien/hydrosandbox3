"""Run XFOIL with no screen and read the flap hinge moment of a section.

The runner writes the section to a file, sends one command text to XFOIL, and reads what XFOIL
prints. XFOIL runs with graphics off and with no display. A library that has one empty
function (`scripts/nofpe.c`) is preloaded, because the Ubuntu build of XFOIL stops with
SIGFPE when graphics are off.

XFOIL prints the hinge moment by `1/2 rho V^2 c^2`, positive for a trailing edge UP. The
result `ch` of `hinge_sweep` has the opposite sign: positive for a trailing edge down.
"""

from __future__ import annotations

import atexit
import functools
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

NOFPE_SOURCE = Path(__file__).with_name("nofpe.c")

_HINGE = re.compile(r"Hinge moment/span =\s*(\S+)")
_LIFT = re.compile(r"\bCL =\s*(\S+)")
_VERSION = re.compile(r"XFOIL Version\s+\S+")
_FAILED = "Convergence failed"


class HingeSweep(NamedTuple):
    """Result of one sweep. `ch` and `cl` are NaN at a hole."""

    ch: NDArray[np.float64]
    cl: NDArray[np.float64]
    version: str


def programs() -> None:
    """Stop with `SystemExit` that names each program that is not on `PATH`."""
    missing = [name for name in ("xfoil", "cc") if shutil.which(name) is None]
    if missing:
        raise SystemExit(f"Program not found on PATH: {', '.join(missing)}")


@functools.cache
def _preload_library() -> Path:
    """Build `nofpe.so` one time in a temporary folder that is removed at exit."""
    folder = Path(tempfile.mkdtemp(prefix="nofpe-"))
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    library = folder / "nofpe.so"
    subprocess.run(
        ["cc", "-shared", "-fPIC", "-o", str(library), str(NOFPE_SOURCE)],
        check=True,
        capture_output=True,
    )
    return library


def _order(alpha_deg: NDArray[np.float64]) -> list[int | None]:
    """Order of the points inside one XFOIL process.

    First the incidence nearest to zero and the ones above it, going up. Then `INIT`, and the
    same start point again with the ones below it, going down. `None` is the `INIT` mark.
    The start point of the second part is a repeat: its result is not used.
    """
    start = int(np.argmin(np.abs(alpha_deg)))
    up = sorted(
        (i for i in range(len(alpha_deg)) if alpha_deg[i] >= alpha_deg[start]),
        key=lambda i: alpha_deg[i],
    )
    down = sorted(
        (i for i in range(len(alpha_deg)) if alpha_deg[i] < alpha_deg[start]),
        key=lambda i: -alpha_deg[i],
    )
    order: list[int | None] = list(up)
    if down:
        order += [None, start, *down]
    return order


def _commands(
    order: list[int | None],
    alpha_deg: NDArray[np.float64],
    hinge: tuple[float, float],
    re_number: float,
    n_crit: float,
    xtr: float,
) -> str:
    lines = ["PLOP", "G F", "", "LOAD section.dat", "PANE", "OPER"]
    lines += [f"VISC {re_number:.6g}", "ITER 200"]
    lines += ["VPAR", f"N {n_crit:g}", f"XTR {xtr:g} {xtr:g}", ""]
    lines += [f"FNEW {hinge[0]:.7f} {hinge[1]:.7f}"]
    for item in order:
        if item is None:
            lines.append("INIT")
        else:
            lines += [f"ALFA {alpha_deg[item]:.10g}", "FMOM"]
    lines += ["", "QUIT"]
    return "\n".join(lines) + "\n"


def _number(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        return float("nan")
    return value if np.isfinite(value) else float("nan")


def _points(text: str) -> list[tuple[float, float]]:
    """One (minus FMOM, CL) pair for each `FMOM` print. A failed point gives NaN."""
    points: list[tuple[float, float]] = []
    lift = float("nan")
    failed = False
    for line in text.splitlines():
        if _FAILED in line:
            failed = True
        found = _LIFT.search(line)
        if found:
            lift = _number(found.group(1))
        found = _HINGE.search(line)
        if found:
            moment = _number(found.group(1))
            if failed or not np.isfinite(lift) or not np.isfinite(moment):
                points.append((float("nan"), float("nan")))
            else:
                points.append((-moment, lift))
            lift = float("nan")
            failed = False
    return points


def hinge_sweep(
    coordinates: NDArray[np.float64],
    hinge: tuple[float, float],
    alpha_deg: NDArray[np.float64],
    re: float,
    n_crit: float,
    xtr: float,
    *,
    time_limit_s: float = 60.0,
) -> HingeSweep:
    """Hinge moment and lift of a section at each incidence.

    `coordinates` is (N, 2) in the Selig order. `hinge` is the point of `FNEW`. `xtr` is the
    forced transition place on both sides; 1.0 is the free setting. `ch` is by
    `1/2 rho V^2 c^2`, minus the print of `FMOM`. A point that did not converge is a hole.
    A process that ends early, or that passes the time limit, leaves holes for the rest.
    """
    programs()
    alpha = np.asarray(alpha_deg, dtype=np.float64).reshape(-1)
    ch = np.full(alpha.shape, np.nan)
    cl = np.full(alpha.shape, np.nan)
    if alpha.size == 0:
        return HingeSweep(ch, cl, "")
    order = _order(alpha)
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    env["LD_PRELOAD"] = str(_preload_library())
    with tempfile.TemporaryDirectory(prefix="xfoil-") as folder:
        rows = "".join(f"{x:.7f} {y:+.7f}\n" for x, y in np.asarray(coordinates))
        Path(folder, "section.dat").write_text("section\n" + rows)
        commands = _commands(order, alpha, hinge, re, n_crit, xtr)
        try:
            done = subprocess.run(
                ["xfoil"],
                check=False,
                input=commands.encode(),
                capture_output=True,
                cwd=folder,
                env=env,
                timeout=time_limit_s,
            )
            raw = done.stdout
        except subprocess.TimeoutExpired as error:
            raw = error.stdout or b""
    text = raw.decode(errors="replace")
    version = _VERSION.search(text)
    points = _points(text)
    # An `INIT` mark has no print. The repeated start point is read but not stored.
    marks = [item for item in order if item is not None]
    seen: set[int] = set()
    for item, (moment, lift) in zip(marks, points, strict=False):
        if item in seen:
            continue
        seen.add(item)
        ch[item] = moment
        cl[item] = lift
    return HingeSweep(ch, cl, version.group(0) if version else "")
