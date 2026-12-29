"""Run XFOIL with no screen and read the flap hinge moment and the lowest pressure of a section.

The runner writes the section to a file, sends one command text to XFOIL, and reads what XFOIL
prints. XFOIL runs with graphics off and with no display. A library that has one empty
function (`scripts/nofpe.c`) is preloaded, because the Ubuntu build of XFOIL stops with
SIGFPE when graphics are off.

XFOIL prints the hinge moment by `1/2 rho V^2 c^2`, positive for a trailing edge UP. The
result `ch` of `hinge_sweep` has the opposite sign: positive for a trailing edge down.

`CPMN` prints the lowest pressure coefficient of the viscous solution on the surface and its place.
It only prints: the solution of the next point does not depend on it.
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
import time
from pathlib import Path
from typing import NamedTuple, cast

import numpy as np
from numpy.typing import NDArray

NOFPE_SOURCE = Path(__file__).with_name("nofpe.c")

_HINGE = re.compile(r"Hinge moment/span =\s*(\S+)\s+x\s+1/2 rho V\s+c\b")
_PRESSURE = re.compile(r"Minimum Viscous\s+Cp =\s*(\S+)\s+at x =\s*(\S+)")
_LIFT = re.compile(r"^\s*a =\s*(\S+)\s+CL =\s*(\S+)")
ALPHA_TOLERANCE_DEG = 1e-3
FAILED_IN_A_ROW = 3
"""A process is killed after this many points in a row that did not converge: past the stall
each point costs 200 iterations. The count starts again at the downward part."""
SILENCE_LIMIT_S = 3.0
"""A process that prints nothing for this long is hung and is killed. A normal run prints a
chunk at least every 0.01 s (measured at flap 0 on two sections); XFOIL can also hang without
output. The points before the hang stay; the points of that direction after it are holes."""
OUTPUT_LIMIT_BYTES = 16 * 1024 * 1024
"""The most text that one process may print. A normal sweep prints about 1 MB. XFOIL prints
`TRCHEK2 ... NaN` without end after its viscous solve goes to NaN (16 MB/s measured), so the
text is cut and the process is killed. The points before the cut stay and the rest are holes."""
_VERSION = re.compile(r"XFOIL Version\s+\S+")
_FAILED = re.compile(r"VISCAL:\s+Convergence failed")
"""The line of a point that did not converge. XFOIL also prints `MRCHDU: Convergence failed at
...` (and `MRCHUE`, `TRCHEK2 ... N2 convergence failed`) inside the iterations of a point: these
are warnings of the boundary-layer march, and the point can converge after them."""


type Point = tuple[float, float, float, float, float]


class HingeSweep(NamedTuple):
    """Result of one sweep. All values are NaN at a hole. `cp_min` is the lowest pressure
    coefficient of the surface and `x_cp_min` its place, x / c."""

    ch: NDArray[np.float64]
    cl: NDArray[np.float64]
    cp_min: NDArray[np.float64]
    x_cp_min: NDArray[np.float64]
    version: str
    killed: str = ""
    """Why a process of the sweep was killed: "nan", "failed", "cap", "silence" or "time"
    (see `_run`), or "ended" when it ended by itself before its last point; "" when none was.
    The reasons of two processes are joined by a comma."""


def programs() -> None:
    """Stop with `SystemExit` that names each program that is not on `PATH`."""
    missing = [name for name in ("xfoil", "cc") if shutil.which(name) is None]
    if missing:
        raise SystemExit(f"Program not found on PATH: {', '.join(missing)}")


@functools.cache
def preload_library() -> Path:
    """Build `nofpe.so` one time in a temporary folder that is removed at exit. A caller that
    runs sweeps in threads calls it one time before the threads start."""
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
         output_limit: int, up_count: int) -> tuple[bytes, str]:
    """Run XFOIL on `commands` and give its text and the reason of a kill ("" when the process
    ended by itself). The process is killed (the reason in brackets): at the first line with
    `NaN` ("nan"), after `FAILED_IN_A_ROW` points in a row that did not converge ("failed"), at
    the output limit ("cap"), when it prints nothing for `SILENCE_LIMIT_S` ("silence") and at
    the time limit ("time"). The text is cut at the last line end then. The points not reached
    are holes. The count of failed points starts again after the first `up_count` prints (the
    upward part). The process is always ended before this function returns."""
    process = subprocess.Popen(
        ["xfoil"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        cwd=folder, env=env,
    )
    assert process.stdin is not None and process.stdout is not None
    stream = cast(io.BufferedReader, process.stdout)
    stdin = process.stdin
    chunks: list[bytes] = []
    reason: list[str] = []
    last = [time.monotonic()]

    def write() -> None:
        try:
            stdin.write(commands.encode())
            stdin.close()
        except OSError:  # the process ended before it read all
            pass

    def read() -> None:
        size = 0  # bytes of the text kept before this chunk
        failed = False
        streak = 0
        prints = 0
        rest = b""
        while chunk := stream.read1(1 << 16):
            last[0] = time.monotonic()
            rest_before = rest
            buffer = rest + chunk
            lines = buffer.split(b"\n")
            rest = lines.pop()
            end = 0  # end of the line in `buffer`
            for line in lines:
                end += len(line) + 1
                text = line.decode(errors="replace")
                failed = failed or _FAILED.search(text) is not None
                ended_part = False
                if _HINGE.search(text):
                    streak = streak + 1 if failed else 0
                    failed = False
                    prints += 1
                    ended_part = prints == up_count
                kept = size + end - len(rest_before)
                why = ("nan" if b"NaN" in line else "failed" if streak >= FAILED_IN_A_ROW
                       else "cap" if kept > output_limit else "")
                if why:
                    # The text ends at the end of this line: what came after it in the same
                    # chunk is dropped, so the result does not depend on the size of a chunk.
                    chunks.append(chunk[: max(0, end - len(rest_before))])
                    reason.append(why)
                    process.kill()
                    return
                if ended_part:  # INIT follows: the downward part counts its own failures
                    streak = 0
            chunks.append(chunk)
            size += len(chunk)

    reader = threading.Thread(target=read, daemon=True)
    try:
        threading.Thread(target=write, daemon=True).start()
        reader.start()
        start = time.monotonic()
        while reader.is_alive():
            reader.join(min(0.05, time_limit_s / 4))
            now = time.monotonic()
            if reader.is_alive() and (now - last[0] > SILENCE_LIMIT_S
                                      or now - start > time_limit_s):
                reason.append("silence" if now - last[0] > SILENCE_LIMIT_S else "time")
                break
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
        reader.join()
        stream.close()
    raw = b"".join(chunks)
    # The cut can fall inside a line: drop the text after the last line end.
    return (raw[: raw.rfind(b"\n") + 1] if reason else raw), (reason[0] if reason else "")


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
            lines += [f"ALFA {alpha_deg[item]:.10g}", "CPMN", "FMOM"]
    lines += ["", "QUIT"]
    return "\n".join(lines) + "\n"


def _number(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        return float("nan")
    return value if np.isfinite(value) else float("nan")


def _points(text: str) -> list[Point]:
    """One `Point` (incidence, minus FMOM, CL, lowest pressure, its place) for each complete
    `FMOM` print, the last print of a point.

    The incidence is the one of the last `a = ... CL = ...` line before the print; it is NaN
    when there is none. A failed point keeps its incidence and has NaN for the others.
    """
    points: list[Point] = []
    nan = float("nan")
    incidence = lift = cp = place = nan
    failed = False
    for line in text.splitlines():
        if _FAILED.search(line):
            failed = True
        found = _LIFT.search(line)
        if found:
            incidence = _number(found.group(1))
            lift = _number(found.group(2))
        found = _PRESSURE.search(line)
        if found:
            cp, place = _number(found.group(1)), _number(found.group(2))
        found = _HINGE.search(line)
        if found:
            moment = _number(found.group(1))
            if failed or not np.isfinite(lift) or not np.isfinite(moment):
                points.append((incidence, nan, nan, nan, nan))
            else:
                points.append((incidence, -moment, lift, cp, place))
            incidence = lift = cp = place = nan
            failed = False
    return points


def _assign(
    marks: list[int],
    alpha: NDArray[np.float64],
    points: list[Point],
) -> NDArray[np.float64]:
    """The rows `ch`, `cl`, `cp_min` and `x_cp_min` over the asked points. Each asked point gets
    the print that has its own incidence. Else it is a hole.

    The prints are read in order. A print that does not match the next asked incidence is
    kept for the next asked point, so one lost print makes one hole and not a shift.
    """
    out = np.full((4, alpha.size), np.nan)
    seen: set[int] = set()
    cursor = 0
    for item in marks:
        matched = (
            cursor < len(points) and abs(points[cursor][0] - alpha[item]) <= ALPHA_TOLERANCE_DEG
        )
        if not matched:
            continue
        values = points[cursor][1:]
        cursor += 1
        # The repeated start point of the downward part is read but not stored.
        if item not in seen:
            seen.add(item)
            out[:, item] = values
    return out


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
    """Hinge moment, lift and lowest pressure of a section at each incidence.

    `coordinates` is (N, 2) in the Selig order. `hinge` is the point of `FNEW`. `xtr` is the
    forced transition place on both sides; 1.0 is the free setting. `ch` is by
    `1/2 rho V^2 c^2`, minus the print of `FMOM`. A point that did not converge is a hole.
    A process that is killed (`_run`), or that ends by itself before its last point ("ended"),
    leaves holes for the rest. A process that stops before its downward part, for a reason
    that is not silence, is run once more for that part.
    """
    programs()
    alpha = np.asarray(alpha_deg, dtype=np.float64).reshape(-1)
    if alpha.size == 0:
        return HingeSweep(np.empty(0), np.empty(0), np.empty(0), np.empty(0), "")
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    env["LD_PRELOAD"] = str(preload_library())
    # The Fortran runtime buffers a pipe in blocks: a slow point would look like silence.
    env["GFORTRAN_UNBUFFERED_ALL"] = "1"
    order = _order(alpha)
    up_count = order.index(None) if None in order else len(order)
    text, points, killed = _process(order, up_count, alpha, hinge, re, n_crit, xtr,
                                    coordinates, env, time_limit_s, output_limit)
    rows = _assign([item for item in order if item is not None], alpha, points)
    version = _VERSION.search(text)
    # A process that stops before its downward part gets one more process for that part only:
    # the start point first, then the points below it. A stop inside the downward part is not
    # run again. A hang (silence) is not run again: the points after it stay holes.
    if killed not in ("", "silence") and None in order and len(points) <= up_count:
        again = order[up_count + 1:]
        text2, points2, killed2 = _process(again, len(again), alpha, hinge, re, n_crit, xtr,
                                           coordinates, env, time_limit_s, output_limit)
        rows2 = _assign([i for i in again if i is not None], alpha, points2)
        fill = np.isnan(rows[0])
        rows[:, fill] = rows2[:, fill]
        version = version or _VERSION.search(text2)
        killed = f"{killed},{killed2}" if killed2 else killed
    ch, cl, cp_min, x_cp_min = rows
    return HingeSweep(ch, cl, cp_min, x_cp_min, version.group(0) if version else "", killed)


def _process(order, up_count, alpha, hinge, re, n_crit, xtr, coordinates, env, time_limit_s,
             output_limit) -> tuple[str, list[Point], str]:
    """The text that one XFOIL process prints for `order`, its points (`_points`) and the
    reason of a kill. A process that ends by itself with fewer prints than the points of
    `order` has the reason "ended"."""
    with tempfile.TemporaryDirectory(prefix="xfoil-") as folder:
        rows = "".join(f"{x:.7f} {y:+.7f}\n" for x, y in np.asarray(coordinates))
        Path(folder, "section.dat").write_text("section\n" + rows)
        commands = _commands(order, alpha, hinge, re, n_crit, xtr)
        raw, killed = _run(commands, folder, env, time_limit_s, output_limit, up_count)
    text = raw.decode(errors="replace")
    points = _points(text)
    if not killed and len(points) < sum(item is not None for item in order):
        killed = "ended"
    return text, points, killed
