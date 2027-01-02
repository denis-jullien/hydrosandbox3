"""One run of a case: mesh, checkMesh, steady run with a watcher, URANS continuation, post and
the result record (spec 5.4 and 5.6).

The watcher comes from the spike (`scripts/case.py`, `run_solver` and `conv_state`): every
20 s it reads the force output. It judges the stop rule at fixed checkpoints only (every 100
steady iterations, every 0.01 c/U of URANS; ruling R13): the steady run meets the rule of spec
5.4, or it is in a limit cycle; the URANS run meets the window rule. At the first checkpoint
that stops the run, it writes `stopAt noWriteNow`. Then it cuts the output at that checkpoint,
so the result does not depend on the machine speed or on the time between two reads.
`result.json` is written last.
"""

import math
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from hydrosandbox_cfd import foam, post, views
from hydrosandbox_cfd.case import (
    STEADY_CHECK,
    STEADY_MAX_ITER,
    URANS_CHECK,
    CaseResult,
    SectionCase,
    time_folders,
    write_case,
    write_urans,
)
from hydrosandbox_cfd.shape import hinge_point

POLL_S = 20.0
"""The time between two reads of the force output by the watcher, in seconds."""
CYCLE_AFTER = 4000
"""The limit-cycle test starts at this iteration count (spike)."""
CYCLE_RATIO = 0.7
"""Limit cycle: the `cl` span of the last 500 iterations is above 1e-5 and not below this
fraction of the span of the 500 iterations before (spike)."""
URANS_WINDOW = 0.1
"""The URANS window, in c / U (spec 5.4)."""
HINGE_CHECK = 1e-3
"""The second hinge moment must agree with `forces` within this fraction (spec 5.6, band B5)."""
YPLUS_MEAN_MAX = 1.0
YPLUS_MAX_AWAY = 2.0


def steady_stop(h: dict[str, NDArray]) -> str | None:
    """Why the watcher stops a steady run now: "converged" (the rule of spec 5.4, from
    `post.classify_steady`), "limit cycle" (the spike's test), or `None` (go on)."""
    n = len(h["it"])
    if n < post.SPAN_WINDOW:
        return None
    if post.classify_steady(h).converged:
        return "converged"
    if n >= CYCLE_AFTER:
        w = post.SPAN_WINDOW
        span = float(np.ptp(h["cl"][-w:]))
        before = float(np.ptp(h["cl"][-2 * w:-w]))
        if span > post.SPAN_LIMIT and span > CYCLE_RATIO * before:
            return "limit cycle"
    return None


def urans_stop(h: dict[str, NDArray]) -> str | None:
    """"settled" when the window rule of spec 5.4 holds, else `None`."""
    if len(h["it"]) < 2:
        return None
    value = post.settled_urans(h["it"], h, window=URANS_WINDOW)
    return None if value is None else "settled"


# ---------------------------------------------------------------- checkMesh

_AR = re.compile(r"High aspect ratio cells found, Max aspect ratio: ([\d.eE+-]+), "
                 r"number of cells (\d+)")


def _number(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text)
    return float(m.group(1)) if m else None


def read_check_mesh(text: str) -> tuple[dict[str, Any], list[str]]:
    """The numbers of a `checkMesh` log, and one health flag for each failed check (a line that
    starts with `***`). A failed check is a flag, not a refusal: the resolved blunt base gives
    cells of a high aspect ratio by design (ruling R3)."""
    cells = _number(r"cells:\s+(\d+)", text)
    ar = _AR.search(text)
    numbers: dict[str, Any] = {
        "cells": None if cells is None else int(cells),
        "max_non_orthogonality": _number(r"Mesh non-orthogonality Max: ([\d.eE+-]+)", text),
        "mean_non_orthogonality": _number(
            r"Mesh non-orthogonality Max: [\d.eE+-]+ average: ([\d.eE+-]+)", text),
        "max_skewness": _number(r"Max skewness = ([\d.eE+-]+)", text),
        "max_aspect_ratio": float(ar.group(1)) if ar else _number(
            r"Max aspect ratio = ([\d.eE+-]+)", text),
        "ok": "Mesh OK." in text,
    }
    flags = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("***"):
            continue
        m = _AR.search(line)
        if m:
            flags.append(f"checkMesh: high aspect ratio {float(m.group(1)):.0f} "
                         f"({int(m.group(2))} cells)")
        else:
            flags.append("checkMesh: " + line.lstrip("*").strip())
    return numbers, flags


# ---------------------------------------------------------------- health


def hinge_error(check: post.WallCheck, ch_forces: float) -> float:
    """The relative difference of the second hinge moment from the `forces` value."""
    return abs(check.ch_own - ch_forces) / max(abs(ch_forces), 1e-12)


def health_flags(check: post.WallCheck, ch_forces: float) -> list[str]:
    """The flags of spec 5.6 from the wall check and the `forces` hinge moment at the same time.
    The last flag is always "cd not verified". checkMesh flags come from `read_check_mesh`."""
    flags = []
    if check.yplus_mean >= YPLUS_MEAN_MAX:
        flags.append(f"y+ mean {check.yplus_mean:.3g} on the walls (limit {YPLUS_MEAN_MAX:g})")
    if check.yplus_max_away >= YPLUS_MAX_AWAY:
        flags.append(f"y+ max {check.yplus_max_away:.3g} away from the trailing-edge corner "
                     f"(limit {YPLUS_MAX_AWAY:g})")
    error = hinge_error(check, ch_forces)
    if error > HINGE_CHECK:
        flags.append(f"second hinge moment {check.ch_own:.6g} differs from forces "
                     f"{ch_forces:.6g} by {100 * error:.3g} % (limit {100 * HINGE_CHECK:g} %)")
    if check.reversed_x is not None:
        flags.append(f"reversed wall shear on the flap from x = {check.reversed_x:.4g}")
    if check.near_separation_x is not None:
        flags.append(f"near separation (cf < {post.NEAR_SEPARATION_CF:g}) on the flap from "
                     f"x = {check.near_separation_x:.4g}")
    flags.append("cd not verified")
    return flags


# ---------------------------------------------------------------- runs


def _write_stop(folder: Path) -> None:
    """Write `stopAt noWriteNow` into `system/controlDict` in one step.

    The solver reads `controlDict` again when its time stamp changes. foamlib writes a file by
    truncate and write, so the solver can read an empty file and stop with an error. So the edit
    goes to a temporary file in the same folder, and `os.replace` puts it in place. The solver
    writes no fields at this stop: the fields of the stop checkpoint are already on disk."""
    from foamlib import FoamFile  # pyright: ignore[reportMissingImports]

    path = folder / "system/controlDict"
    temp = path.with_name(f".controlDict.{os.getpid()}.tmp")
    try:
        shutil.copyfile(path, temp)
        with FoamFile(temp) as f:
            f["stopAt"] = "noWriteNow"
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def checkpoints(step: float, end: float) -> list[float]:
    """The checkpoints `step, 2 step, ...` up to `end`, and `end` itself."""
    n = math.floor(end / step + 1e-9)
    points = [round(k * step, 10) for k in range(1, n + 1)]
    if not points or points[-1] < end - 1e-9 * step:
        points.append(float(end))
    return points


def cut_history(h: dict[str, NDArray], at: float, tol: float) -> dict[str, NDArray]:
    """The history up to the time (or iteration) `at`."""
    keep = h["it"] <= at + tol
    return {k: v[keep] for k, v in h.items()}


def _time_of(folder: Path, at: float, tol: float) -> Path | None:
    for d in time_folders(folder):
        if abs(float(d.name) - at) <= tol:
            return d
    return None


class _Judge:
    """The stop rule, judged at fixed checkpoints only (ruling R13).

    For each checkpoint in order, the rule sees the history cut at that checkpoint. So the
    stop point and the history up to it are a function of the case, not of the time between two
    reads or of the machine speed. When a checkpoint does not stop the run, the fields of the
    checkpoints before it are deleted: the stop checkpoint always has its fields on disk."""

    def __init__(self, folder: Path, grid: list[float],
                 rule: Callable[[dict[str, NDArray]], str | None]):
        self.folder, self.grid, self.rule = folder, grid, rule
        self.tol = 1e-6 * (grid[0] if grid else 1.0)
        self.next = 0
        self.reason: str | None = None
        self.stop: float | None = None

    def update(self, h: dict[str, NDArray]) -> None:
        """Judge each checkpoint that the history now covers, up to the first stop."""
        while self.stop is None and self.next < len(self.grid):
            at = self.grid[self.next]
            if len(h["it"]) == 0 or h["it"][-1] < at - self.tol:
                return
            reason = self.rule(cut_history(h, at, self.tol))
            if reason is not None:
                self.reason, self.stop = reason, at
                return
            if self.next > 0:
                old = _time_of(self.folder, self.grid[self.next - 1], self.tol)
                if old is not None:
                    shutil.rmtree(old, ignore_errors=True)
            self.next += 1

    def last_judged(self) -> float | None:
        return self.stop if self.stop is not None else (
            self.grid[self.next - 1] if self.next > 0 else None)


def _cut_run(folder: Path, at: float, tol: float) -> None:
    """Remove all output after the checkpoint `at`: the later time folders and the later rows of
    each `postProcessing` file. Raises `OpenFoamFailed` when the fields of `at` are missing."""
    if _time_of(folder, at, tol) is None:
        raise foam.OpenFoamFailed(f"the fields of the stop point {at:g} are missing in {folder}")
    for d in time_folders(folder):
        if abs(float(d.name) - at) > tol:
            shutil.rmtree(d)
    for path in (folder / "postProcessing").rglob("*.dat"):
        lines = path.read_text().splitlines(keepends=True)
        kept = []
        for line in lines:
            if line.startswith("#") or not line.strip():
                kept.append(line)
                continue
            try:
                t = float(line.split()[0])
            except ValueError:
                continue  # a cut line
            if t <= at + tol:
                kept.append(line)
        path.write_text("".join(kept))


def _watch(proc: subprocess.Popen, program: str, folder: Path,
           read: Callable[[], dict[str, NDArray]], judge: _Judge, poll_s: float) -> None:
    """Wait for `proc`. Every `poll_s` read the history and let `judge` judge the new
    checkpoints; at the first stop write `stopAt noWriteNow` one time. When the run ends, judge the
    checkpoints that are left. Then cut the output at the stop point (the stop checkpoint, or the
    last checkpoint when no checkpoint stops the run). On any error (also Ctrl-C) the process is
    ended by its pid."""
    try:
        while True:
            try:
                proc.wait(timeout=poll_s)
                break
            except subprocess.TimeoutExpired:
                pass
            if judge.stop is not None:
                continue
            try:
                h = read()
            except (OSError, ValueError, IndexError):  # a file that is being written
                continue
            judge.update(h)
            if judge.stop is not None:
                _write_stop(folder)
    except BaseException:
        foam.stop(proc)
        raise
    if proc.returncode != 0:
        raise foam.OpenFoamFailed(
            f"{program} failed with code {proc.returncode} in {folder} (see log.{program})")
    if judge.stop is None:
        judge.update(read())
    at = judge.last_judged()
    if at is None:
        raise foam.OpenFoamFailed(f"{program} ended before its first checkpoint in {folder}")
    _cut_run(folder, at, judge.tol)


def _coefficients(values: dict[str, float]) -> dict[str, float]:
    return {k: float(values[k]) for k in ("cl", "cd", "cm", "ch", "ch_f")}


class Foil(Protocol):
    """What the steady run needs of a case."""

    @property
    def alpha_deg(self) -> float: ...
    @property
    def hinge(self) -> float: ...


def run_steady(case: Foil, folder: Path, scope: foam.Scope,
                poll_s: float) -> tuple[post.Steady, dict[str, Any]]:
    t0 = time.monotonic()

    def read() -> dict[str, NDArray]:
        return post.history(folder, case.alpha_deg, case.hinge)

    judge = _Judge(folder, checkpoints(STEADY_CHECK, STEADY_MAX_ITER), steady_stop)
    proc = scope.start(["simpleFoam"], folder, "simpleFoam")
    _watch(proc, "simpleFoam", folder, read, judge, poll_s)
    h = read()
    steady = post.classify_steady(h)
    reason = judge.reason
    if reason is None:
        reason = "converged" if steady.converged else "iteration limit"
    return steady, {
        "stop": reason,
        "converged": steady.converged,
        "means": _coefficients(steady.means._asdict()),
        "half_amplitudes": _coefficients(steady.half_amplitudes._asdict()),
        "residual_drops": steady.residual_drops,
        "iterations": steady.iterations,
        "wall_s": time.monotonic() - t0,
    }


def _period(t: NDArray, v: NDArray) -> float | None:
    """The mean time between upward crossings of the mean (the spike's `urans_post`)."""
    c = v - np.mean(v)
    up = t[1:][(c[:-1] < 0.0) & (c[1:] >= 0.0)]
    return float(np.mean(np.diff(up))) if len(up) > 2 else None


def _run_urans(case: SectionCase, folder: Path, scope: foam.Scope, limit: float,
               poll_s: float) -> tuple[dict[str, Any], post.Coefficients | None, Path]:
    t0 = time.monotonic()
    urans = write_urans(folder, limit, case.urans_step)

    def read() -> dict[str, NDArray]:
        return post.history(urans, case.alpha_deg, case.hinge)

    judge = _Judge(urans, checkpoints(URANS_CHECK, limit), urans_stop)
    proc = scope.start(["pimpleFoam"], urans, "pimpleFoam")
    _watch(proc, "pimpleFoam", urans, read, judge, poll_s)
    reason = judge.reason
    h = read()
    t = h["it"]
    value = post.settled_urans(t, h, window=URANS_WINDOW)
    last = t > t[-1] - URANS_WINDOW
    info = {
        "stop": reason or ("time limit" if value is None else "settled"),
        "value": None if value is None else value._asdict(),
        "ptp": {k: float(np.ptp(h[k][last])) for k in ("cl", "cd", "cm", "ch", "ch_f")},
        "period": _period(t[last], h["cl"][last]),
        "t_end": float(t[-1]),
        "limit": float(limit),
        "steps": len(t),
        "wall_s": time.monotonic() - t0,
    }
    return info, value, urans


def _sample_wall(scope: foam.Scope, folder: Path) -> None:
    scope.run(["postProcess", "-dict", "system/wallSample", "-latestTime", "-fields",
               "(p wallShearStress yPlus)"], folder, "wallSample")


def run_case(case: SectionCase, folder: Path, scope: foam.Scope, *,
             poll_s: float = POLL_S) -> CaseResult:
    """Run one case in `folder` (absent or empty) and give its result record.

    The steps: the case files, `blockMesh`, `checkMesh`, `simpleFoam` with the watcher; when the
    steady run does not meet the rule, the URANS continuation to `case.urans_limit` (c/U; 0 runs
    no URANS); the wall sample of the last run; the health. The four view files of spec 5.10 come
    before the record. `folder/result.json` is written last.
    Each OpenFOAM process runs in a capped scope of `scope`."""
    t0 = time.monotonic()
    folder = Path(folder)
    openfoam = foam.openfoam_version()
    key = case.key
    plan = write_case(case, folder)
    scope.run(["blockMesh"], folder, "blockMesh")
    scope.run(["checkMesh", "-constant"], folder, "checkMesh")
    numbers, mesh_flags = read_check_mesh((folder / "log.checkMesh").read_text())

    steady, steady_info = run_steady(case, folder, scope, poll_s)
    urans_info = None
    run_dir = folder
    if steady.converged:
        klass, value = "converged", steady.means
    else:
        value = None
        if case.urans_limit > 0.0:
            urans_info, value, run_dir = _run_urans(case, folder, scope, case.urans_limit, poll_s)
        klass = "not settled" if value is None else "settled by URANS"
    steady_info = {"class": klass, **steady_info}

    _sample_wall(scope, run_dir)
    xy = hinge_point(case.airfoil, case.hinge)
    check = post.wall_check(run_dir, xy, case.alpha_deg, case.hinge)
    h = post.history(run_dir, case.alpha_deg, case.hinge)
    ch_forces = float(h["ch"][-1])  # the forces at the time of the sampled fields
    flags = mesh_flags + health_flags(check, ch_forces)
    view_files, view_flag = views.run_views(folder, run_dir, case)
    if view_flag is not None:
        flags.insert(-1, view_flag)  # "cd not verified" stays the last flag

    result = CaseResult(
        key=key,
        case=case.as_dict(),
        mesh={"n_cells": numbers["cells"], "n_cells_plan": plan.n_cells, "hte": plan.hte,
              "base_cells": plan.base_cells, "layer": plan.layer, "check_mesh": numbers},
        steady=steady_info,
        urans=urans_info,
        value=value,
        health={
            "wall": {**check._asdict(), "ch_forces": ch_forces,
                     "ch_error": hinge_error(check, ch_forces),
                     "sampled": str(run_dir.relative_to(folder)),
                     "time": time_folders(run_dir)[-1].name},
            "flags": flags,
        },
        wall_s=time.monotonic() - t0,
        openfoam=openfoam,
        views=view_files,
    )
    (folder / "result.json").write_text(result.to_json())
    return result
