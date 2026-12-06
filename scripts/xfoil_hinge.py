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
import io
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import NamedTuple, cast

import numpy as np
from numpy.typing import NDArray

NOFPE_SOURCE = Path(__file__).with_name("nofpe.c")

_HINGE = re.compile(r"Hinge moment/span =\s*(\S+)\s+x\s+1/2 rho V\s+c\b")
_LIFT = re.compile(r"^\s*a =\s*(\S+)\s+CL =\s*(\S+)")
ALPHA_TOLERANCE_DEG = 1e-3
FAILED_IN_A_ROW = 3
"""A process is killed after this many points in a row that did not converge: past the stall
each point costs 200 iterations."""
OUTPUT_LIMIT_BYTES = 16 * 1024 * 1024
"""The most text that one process may print. A normal sweep prints about 1 MB. XFOIL prints
`TRCHEK2 ... NaN` without end after its viscous solve goes to NaN (16 MB/s measured), so the
text is cut and the process is killed. The points before the cut stay and the rest are holes."""
_VERSION = re.compile(r"XFOIL Version\s+\S+")
_FAILED = "Convergence failed"


class HingeSweep(NamedTuple):
    """Result of one sweep. `ch` and `cl` are NaN at a hole."""

    ch: NDArray[np.float64]
    cl: NDArray[np.float64]
    version: str
    killed: bool = False
    """True when a process of the sweep was killed (output limit or time limit)."""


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
    command = ["cc", "-shared", "-fPIC", "-o", str(library), str(NOFPE_SOURCE)]
    done = subprocess.run(command, check=False, capture_output=True, text=True)
    if done.returncode != 0:
        raise SystemExit(
            f"The build of the preload library failed: {' '.join(command)}\n{done.stderr}"
        )
    return library


def _run(commands: str, folder: str, env: dict[str, str], time_limit_s: float,
         output_limit: int) -> tuple[bytes, bool]:
    """Run XFOIL on `commands` and give its text and whether the process was killed. The process
    is killed at the time limit, at the output limit, at the first line with `NaN` and after
    `FAILED_IN_A_ROW` points in a row that did not converge. The text is cut at the last line end
    then. The points not reached are holes."""
    process = subprocess.Popen(
        ["xfoil"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        cwd=folder, env=env,
    )
    assert process.stdin is not None and process.stdout is not None
    stream = cast(io.BufferedReader, process.stdout)
    chunks: list[bytes] = []
    cut = threading.Event()

    def write() -> None:
        try:
            process.stdin.write(commands.encode())  # pyright: ignore[reportOptionalMemberAccess]
            process.stdin.close()  # pyright: ignore[reportOptionalMemberAccess]
        except OSError:  # the process ended before it read all
            pass

    def read() -> None:
        size = 0
        failed = False
        streak = 0
        rest = b""
        while chunk := stream.read1(1 << 16):
            chunks.append(chunk)
            size += len(chunk)
            lines = (rest + chunk).split(b"\n")
            rest = lines.pop()
            for line in lines:
                failed = failed or _FAILED.encode() in line
                if _HINGE.search(line.decode(errors="replace")):
                    streak = streak + 1 if failed else 0
                    failed = False
                if b"NaN" in line or streak >= FAILED_IN_A_ROW or size > output_limit:
                    cut.set()
                    process.kill()
                    return

    threads = [threading.Thread(target=write, daemon=True),
               threading.Thread(target=read, daemon=True)]
    for thread in threads:
        thread.start()
    threads[1].join(time_limit_s)
    if threads[1].is_alive():
        cut.set()
        process.kill()
        threads[1].join()
    process.wait()
    process.stdout.close()
    raw = b"".join(chunks)
    # The cut can fall inside a line: drop the text after the last line end.
    return (raw[: raw.rfind(b"\n") + 1] if cut.is_set() else raw), cut.is_set()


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
    lines += [f"VISC {re_number:.10g}", "ITER 200"]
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


def _points(text: str) -> list[tuple[float, float, float]]:
    """One (incidence, minus FMOM, CL) triple for each complete `FMOM` print.

    The incidence is the one of the last `a = ... CL = ...` line before the print; it is NaN
    when there is none. A failed point keeps its incidence and has NaN for the other two.
    """
    points: list[tuple[float, float, float]] = []
    incidence = lift = float("nan")
    failed = False
    for line in text.splitlines():
        if _FAILED in line:
            failed = True
        found = _LIFT.search(line)
        if found:
            incidence = _number(found.group(1))
            lift = _number(found.group(2))
        found = _HINGE.search(line)
        if found:
            moment = _number(found.group(1))
            if failed or not np.isfinite(lift) or not np.isfinite(moment):
                points.append((incidence, float("nan"), float("nan")))
            else:
                points.append((incidence, -moment, lift))
            incidence = lift = float("nan")
            failed = False
    return points


def _assign(
    marks: list[int],
    alpha: NDArray[np.float64],
    points: list[tuple[float, float, float]],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Give each asked point the print that has its own incidence. Else it is a hole.

    The prints are read in order. A print that does not match the next asked incidence is
    kept for the next asked point, so one lost print makes one hole and not a shift.
    """
    ch = np.full(alpha.shape, np.nan)
    cl = np.full(alpha.shape, np.nan)
    seen: set[int] = set()
    cursor = 0
    for item in marks:
        matched = (
            cursor < len(points) and abs(points[cursor][0] - alpha[item]) <= ALPHA_TOLERANCE_DEG
        )
        if not matched:
            continue
        _, moment, lift = points[cursor]
        cursor += 1
        # The repeated start point of the downward part is read but not stored.
        if item not in seen:
            seen.add(item)
            ch[item], cl[item] = moment, lift
    return ch, cl


def hinge_sweep(
    coordinates: NDArray[np.float64],
    hinge: tuple[float, float],
    alpha_deg: NDArray[np.float64],
    re: float,
    n_crit: float,
    xtr: float,
    *,
    time_limit_s: float = 60.0,
    output_limit: int = OUTPUT_LIMIT_BYTES,
) -> HingeSweep:
    """Hinge moment and lift of a section at each incidence.

    `coordinates` is (N, 2) in the Selig order. `hinge` is the point of `FNEW`. `xtr` is the
    forced transition place on both sides; 1.0 is the free setting. `ch` is by
    `1/2 rho V^2 c^2`, minus the print of `FMOM`. A point that did not converge is a hole.
    A process that ends early, that passes the time limit or that prints more than
    `output_limit` bytes leaves holes for the rest. A killed process that did not reach its
    downward part is run once more for that part.
    """
    programs()
    alpha = np.asarray(alpha_deg, dtype=np.float64).reshape(-1)
    if alpha.size == 0:
        return HingeSweep(np.empty(0), np.empty(0), "")
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    env["LD_PRELOAD"] = str(_preload_library())
    order = _order(alpha)
    text, killed = _text(order, alpha, hinge, re, n_crit, xtr, coordinates, env,
                         time_limit_s, output_limit)
    marks = [item for item in order if item is not None]
    ch, cl = _assign(marks, alpha, _points(text))
    version = _VERSION.search(text)
    # A process killed before its downward part gets one more process for that part only: the
    # start point first, then the points below it. A kill inside the downward part is not run again.
    up_count = order.index(None) if None in order else len(order)
    if killed and None in order and len(_points(text)) <= up_count:
        again = order[up_count + 1:]
        text2, killed2 = _text(again, alpha, hinge, re, n_crit, xtr, coordinates, env,
                         time_limit_s, output_limit)
        ch2, cl2 = _assign([i for i in again if i is not None], alpha, _points(text2))
        fill = np.isnan(ch)
        ch[fill], cl[fill] = ch2[fill], cl2[fill]
        version = version or _VERSION.search(text2)
        killed = killed or killed2
    return HingeSweep(ch, cl, version.group(0) if version else "", killed)


def _text(order, alpha, hinge, re, n_crit, xtr, coordinates, env, time_limit_s, output_limit):
    """The text that one XFOIL process prints for `order`, and whether it was killed."""
    with tempfile.TemporaryDirectory(prefix="xfoil-") as folder:
        rows = "".join(f"{x:.7f} {y:+.7f}\n" for x, y in np.asarray(coordinates))
        Path(folder, "section.dat").write_text("section\n" + rows)
        commands = _commands(order, alpha, hinge, re, n_crit, xtr)
        raw, killed = _run(commands, folder, env, time_limit_s, output_limit)
    return raw.decode(errors="replace"), killed
