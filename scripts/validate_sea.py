"""Make the record of the sea checks P2 and P3 (plan B of stage 6, task 10; spec 8) and F1 with
the columns of S2 (plan C of stage 6, task 6) in `docs/validation/sea.json`, and the page
`docs/validation/sea.md` from that file.

Run it as one heavy job (house rules: read the free GPU memory first, leave 1 GB):

    nvidia-smi --query-gpu=memory.free --format=csv
    systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \\
        pixi run python scripts/validate_sea.py

Options:

- `--parts p2 p3 f1`: run these parts only (default: all). The file keeps the parts that the
  run does not make.
- `--store FOLDER`: the folder of the kept full wave table `wave-<key>.npz` (default: the cache
  folder of `solver.wave_table`, `wave_table.DEFAULT_FILE`). The `"wave"` runs of P2 and F1 read
  the table there. The script gives no store of kept results to `hs.build`: a kept case is read
  back with no march (so with the step time and the health of an earlier run), and the setting
  of P3 is not in the document of a case.
- `--kept FOLDER`: the store folder of the kept drag tables of the MiniPOC of F1 (default `KEPT`);
  F1 reads and writes the kind `drag_table` only there (`f1_minipoc`).
- `--record FILE`: write the record to `FILE` (default `RECORD`); with another file, no page.
- `--probe FROUDE INDEX`: P2 at one point only (the chord Froude number and the index of its
  k_e in the data file), the default surfaces only. Use it with `--record`; never for the
  record.
- `--page`: make the page from the record file again (no case runs).
- `--verdict`: compute the verdict of P2 (`p2_verdict`) again from the points of the record
  file, write it in the file and make the page (no case runs; fix round 1 of task 10: the
  worst difference became signed).

Each part of the record has `version` (the commit and the machine of its run) and
`wave_table`: for P2 and F1 the file name and the key of the wave table that its `"wave"` runs
read (`key_read_at` "march": the key is read at the run); for P3 None (no run reads a table).

P2 (`walree1999` section 5.3, Fig. 5.33, measured by Wilson 1983; the points are in
`tests/validation/data/walree1999_fig533.json`): the rectangular foil of aspect ratio 6,
8 x 16 rings, zero mean incidence, the submergence 0.5 chord, in a regular head sea of
amplitude 0.22 chord, at the chord Froude numbers 1.22 and 3.66 and the reduced encounter
frequencies of the data file. Four runs at each point on the Warp engine: `sea_surface`
"plane" and "calm", each with `free_surface` "image" and "wave". The exit band (D2) is on the
lift amplitude of the run "plane" / "wave" at the Froude number 3.66: 10 % of each measured
point. A band that fails stays in the record: no band is changed to pass.

P3 (spec 8, a record; `walree1999` Table 5.6 gives 0.03 %): the same foil with no free
surface, 2 chords below calm water, in a regular beam sea (heading 90 degrees) of amplitude
0.5 chord at the Froude number 3.66, on the reference engine. Two runs: the sea moves the wake
(`FlowSettings.sea_moves_wake` True) or not (False). `hs.Solve` has no such setting: the script
gives it to the engine of the build (`_set_sea_moves_wake`, a private seam of this script).

F1 (spec 8; sea design 14 and plan C of stage 6): the MiniPOC of
`scripts/validate_free_surface.py` (lift `"factors"`, `free_surface="wave"`, the Warp engine),
trimmed in calm water at 6 m/s and the ride height `MINIPOC_HEIGHT_M`, then held at that trim (a
prescribed march at the velocities, the angles and the pose of the trim) for 20 s in the wind sea
`F1_SEA` at the headings `F1_HEADINGS`. F1 passes when no march has a fault (it ended before its
last step). S2 is the columns `ran_again` (the steps that ran again with a new preconditioner) and
`wake_on_plane` (the free wake nodes put on the plane) of each march: reported, no band.

The script reads one private attribute of `hs.Simulator`: `sim._engine._settings` (the seam of
P3, `_set_sea_moves_wake`). The build notes come off a result by their origin (`"build"`), not
from a private attribute: `_new_lines` keeps the lines of `validate_lift.run_lines` (ruling
H19: the lines whose origin is not `"build"`, and the two stated limits of a run of origin
`"build"`, the steady wave part in unsteady motion and the fp32 band of the engine). The check of
the seam (`_check_seam`) fails for a change of `_engine._settings`.
"""

from __future__ import annotations

import argparse
import cmath
import dataclasses
import functools
import importlib.metadata
import json
import math
import sys
import textwrap
import time
import traceback
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import hydrosandbox as hs
from hydrosandbox.health import Group, HealthLine, Kind, grouped, texts
from hydrosandbox.sea.spectrum import G_MS2
from hydrosandbox.sim.sea_report import POINTS_ABOVE_SEA_KIND
from hydrosandbox.solver import wave_table
from hydrosandbox.solver.surface import PRECONDITIONER_MADE_AGAIN_KIND, WAKE_ON_PLANE_KIND
from hydrosandbox.validation.measure import harmonic
from hydrosandbox.validation.wings import rectangular
from scripts.validate_free_surface import (
    MINIPOC_HEIGHT_M,
    _minipoc,
    _minipoc_trim,
    _pose,
    _trim_motion,
)
from scripts.validate_lift import _version, _write, run_lines

RECORD = ROOT / "docs" / "validation" / "sea.json"
PAGE = ROOT / "docs" / "validation" / "sea.md"
DATA_FILE = ROOT / "tests" / "validation" / "data" / "walree1999_fig533.json"
PARTS = ("p2", "p3", "f1")

CHORD_M = 0.2
"""The chord (free: the case is fixed by the ratios of the data file)."""
ASPECT_RATIO = 6.0
AREA_M2 = ASPECT_RATIO * CHORD_M**2
"""S of `walree1999` eq. 5.1: the planform area projected on the horizontal plane."""
CHORDWISE, SPANWISE = 8, 16
"""The rings of the computation of `walree1999` (N = 8, M = 16, the title of Fig. 5.33)."""
WAKE_CHORDS = 75.0
"""The wake length in chords (the form of check P1 and of `test_unsteady_bands.py`;
`walree1999` section 5.2, "Wake length": at 75 chords the truncation error is below 0.1 %)."""
DENSITY_KGM3 = 1025.0
TE_FRACTION = 0.2
PERIODS = 3
"""Each run lasts 3 encounter periods; `harmonic` fits the last one."""

P2_BAND = 0.10
"""D2 (approved): the lift amplitude within 10 % of each measured point at Fn_c 3.66."""
P2_BANDED_FROUDE = 3.66
P2_RUNS = ("plane/image", "plane/wave", "calm/image", "calm/wave")
"""The runs of P2: `sea_surface` / `free_surface`."""
P2_DEFAULT_RUN = "plane/wave"
"""The run with the defaults of `hs.Solve` (the banded run)."""

P3_FROUDE = 3.66
P3_DEPTH_C = 2.0
P3_AMPLITUDE_C = 0.5
P3_HEADING_DEG = 90.0
P3_K_E_INDEX = 0
"""The period of P3: the sea of the first k_e of Fn_c 3.66 in the data file, the longest sea
of that Froude number (designer: the brief says one period of the data file; the longest is
nearest to the long sea of `walree1999` Table 5.6)."""
P3_SOURCE_CHANGE = 0.0003
"""`walree1999` Table 5.6: 0.03 %."""
SEAM_STEPS = 40
"""The steps of the check of the seam of P3 (designer: enough for wake rows that the sea
moves)."""

F1_SPEED_MS = 6.0
"""The speed of the calm trim of F1 (the speed of check S1)."""
F1_SEA = hs.Sea.of(hs.WindSea(0.2, 2.5, from_deg=0.0), seed=1)
"""The sea of F1 (spec 8: Hs 0.2 m, Tp 2.5 s), one wind sea with the default counts: 225
components."""
F1_HEADINGS = (0.0, 45.0, 90.0, 180.0)
"""The headings of the body x axis of F1 (spec 8). The sea comes from 0 degrees: 0 is a head
sea, 180 a following sea."""
F1_DURATION_S = 20.0
F1_FROM_S = 2.0
"""The mean and the rms of F1 are for `time_s >= F1_FROM_S` (designer: the first 2 s hold the
start state of the march, the flow state of a new march and the first wake)."""
KEPT = Path.home() / "claude-scratch" / "2026-12-07" / "step-time" / "kept"
"""The default store folder of the kept drag tables of the MiniPOC for F1 (`--kept`): the store of
`scripts/measure_step.py` and `scripts/measure_sea_step.py`."""

PAGE_WIDTH = 100
"""The longest line of text of the page; a table row and a quoted health line are longer."""


# Common


@functools.cache
def _data() -> dict[str, Any]:
    """The data file of P2, read one time."""
    return json.loads(DATA_FILE.read_text())


def _speed(froude: float) -> float:
    """U = Fn_c sqrt(g c)."""
    return froude * math.sqrt(G_MS2 * CHORD_M)


def _sea_frequency(k_e: float, speed: float) -> tuple[float, float]:
    """The encounter frequency `omega_e = 2 k_e U / c` and the frequency of the sea `omega`
    (rad/s) of a head sea: the positive root of `omega (1 + omega U / g) = omega_e`
    (`walree1999` eq. 5.10)."""
    omega_e = 2.0 * k_e * speed / CHORD_M
    a = speed / G_MS2
    omega = (-1.0 + math.sqrt(1.0 + 4.0 * a * omega_e)) / (2.0 * a)
    return omega_e, omega


def _solve(froude: float, sea_surface: str, free_surface: str, engine: str,
           store: Path) -> tuple[Any, Any]:
    """The craft of the foil (`rectangular`, ruling R24: camber 0, the default tip inset of the
    aspect-ratio-6 wing of `tests/validation`) and its solve at the U of `froude`, with
    `dt_s = c / (8 U)`, density 1025, `te_fraction` 0.2, wake 75 chords (the form of check P1)."""
    craft, plan = rectangular(aspect_ratio=ASPECT_RATIO, chord_m=CHORD_M, chordwise=CHORDWISE,
                              spanwise=SPANWISE, speed_ms=_speed(froude))
    table = str(store / wave_table.DEFAULT_FILE.name) if free_surface == "wave" else None
    solve = dataclasses.replace(plan, density_kgm3=DENSITY_KGM3, te_fraction=TE_FRACTION,
                                wake_length_m=WAKE_CHORDS * CHORD_M, engine=engine,
                                sea_surface=sea_surface, free_surface=free_surface,
                                wave_table=table)
    return craft, solve


def _build(froude: float, sea_surface: str, free_surface: str, engine: str,
           store: Path) -> Any:
    """The simulator of `_solve` through `hs.mesh` (the gates must pass) and no store."""
    craft, solve = _solve(froude, sea_surface, free_surface, engine, store)
    return hs.build(craft, hs.mesh(craft, solve), solve)


def _new_lines(result: Any) -> tuple[HealthLine, ...]:
    """The health lines of `result` that `validate_lift.run_lines` keeps (ruling H19): the lines
    whose origin is not `"build"`, and the lines of the kinds of `validate_lift.stated_kinds`."""
    return run_lines(result.health_lines)


def _of_kind(groups: Sequence[Group], kind: Kind) -> list[Group]:
    """The groups of `kind` (one for each condition of that kind)."""
    return [group for group in groups if group.line.kind == kind]


def _preconditioner(groups: Sequence[Group]) -> tuple[int, int]:
    """The count of the groups of `PRECONDITIONER_MADE_AGAIN_KIND` and of the steps that they
    cover (the sum of the `count` of each group). `Group.count` is a count of lines; it is the
    count of steps because a condition has one line at a step."""
    found = _of_kind(groups, PRECONDITIONER_MADE_AGAIN_KIND)
    return len(found), sum(group.count for group in found)


def _phase_deg(force: complex, height: complex) -> float:
    """The phase of `force` against `height` (degrees): positive when the force maximum comes
    before the height maximum (`walree1999` Fig. 5.2). With `x ~ Re(A e^{i w t})` the maximum is
    at `w t = -arg(A)`; it comes first when `arg(force) > arg(height)`."""
    return math.degrees(cmath.phase(force / height))


def _check_phase_sign() -> None:
    """A force that leads the height by 30 degrees gives +30 (synthetic records)."""
    t = np.linspace(0.0, 2.0, 401)
    height = np.cos(2.0 * math.pi * t)
    force = np.cos(2.0 * math.pi * t + math.radians(30.0))
    found = _phase_deg(harmonic(t, force, 1.0), harmonic(t, height, 1.0))
    if abs(found - 30.0) > 1e-9:  # designer: a guard of the round-off of the fit, not a band
        raise ValueError(f"phase sign check: {found} deg, not +30")


def _march(sim: Any, speed: float, sea: Any, heading_deg: float, depth_m: float,
           duration_s: float) -> tuple[Any, float]:
    """The result of a run at `speed` in `sea` with the body origin `depth_m` below calm water
    (the height is positive up), and its wall time. A march that stops early fails."""
    case = hs.Prescribed({hs.flight.surge: speed}, duration_s=duration_s, sea=sea,
                         heading_deg=heading_deg, pose={hs.flight.height: -depth_m})
    steps = math.floor(duration_s / sim.solve.dt_s + 1e-9) + 1
    start = time.perf_counter()
    result = sim.prescribed(case)
    wall = time.perf_counter() - start
    if result.time_s is None or len(result.time_s) != steps:
        raise ValueError(f"the march stopped early: {result.health}")
    return result, wall


def _amplitudes(result: Any, frequency_hz: float, amplitude_m: float) -> dict[str, complex]:
    """The first harmonics at `frequency_hz` on the last period: the lift (`-Fz`, positive up;
    the body does not turn), the drag (`-Fx`), the sea height at the body origin; and the drag
    at two times the frequency (a diagnostic). The fit of the height must give the amplitude
    of the sea (a guard on the frequency and the heading)."""
    time_s = result.time_s
    wrench = result.total_wrench_body
    height = harmonic(time_s, result.sea.height_m, frequency_hz)
    # designer: a guard of the round-off of the fit (a wrong frequency or heading is far above
    # 1e-6), not a band.
    if abs(abs(height) / amplitude_m - 1.0) > 1e-6:
        raise ValueError(f"the sea height at the body origin has the amplitude {abs(height)} m "
                         f"at {frequency_hz} Hz, not {amplitude_m} m")
    return {"lift": harmonic(time_s, -wrench[:, 2], frequency_hz),
            "drag": harmonic(time_s, -wrench[:, 0], frequency_hz),
            "drag_2": harmonic(time_s, -wrench[:, 0], 2.0 * frequency_hz),
            "height": height}


# P2


def _p2_point(sim: Any, froude: float, k_e: float) -> dict[str, Any]:
    """One run of P2 at `k_e` on the simulator `sim` of `froude`: the amplitudes in the form of
    Fig. 5.33 (`C_A / (2 zeta_a / c)`, `C = F / (0.5 rho U^2 S)`), the lift phase against the
    sea height at the body origin, the health."""
    speed = _speed(froude)
    omega_e, omega = _sea_frequency(k_e, speed)
    data = _data()
    amplitude_m = data["wave_amplitude_over_chord"] * CHORD_M
    sea = hs.Sea.regular(height_m=2.0 * amplitude_m, period_s=2.0 * math.pi / omega,
                         from_deg=0.0)
    frequency = omega_e / (2.0 * math.pi)
    depth_m = data["submergence_over_chord"] * CHORD_M
    result, wall = _march(sim, speed, sea, 0.0, depth_m, PERIODS / frequency)
    fit = _amplitudes(result, frequency, amplitude_m)
    scale = 0.5 * DENSITY_KGM3 * speed**2 * AREA_M2 * (2.0 * amplitude_m / CHORD_M)
    lines = _new_lines(result)
    count, steps = _preconditioner(grouped(lines))
    return {"lift": abs(fit["lift"]) / scale, "drag": abs(fit["drag"]) / scale,
            "drag_2": abs(fit["drag_2"]) / scale,
            "phase_deg": _phase_deg(fit["lift"], fit["height"]),
            "lift_n": abs(fit["lift"]), "drag_n": abs(fit["drag"]),
            "steps": len(result.time_s), "wall_s": wall,
            "plane_miss_m": float(np.max(result.sea.plane_miss_m)),
            "preconditioner_lines": count, "preconditioner_steps": steps,
            "health": list(texts(lines))}


def p2_walree(store: Path, probe: tuple[float, int] | None = None) -> dict[str, Any]:
    """P2: the four runs at each point of the data file (with `probe`: one point, the default
    run only). One simulator for each Froude number and run (the step depends on U only)."""
    data = _data()
    froudes = [probe[0]] if probe else data["chord_froude"]
    runs = [P2_DEFAULT_RUN] if probe else list(P2_RUNS)
    points: list[dict[str, Any]] = []
    for froude in froudes:
        key = f"{froude:g}"
        k_es = data["k_e"][key]
        indexes = [probe[1]] if probe else list(range(len(k_es)))
        rows = [{"chord_froude": froude, "k_e": k_es[i], "speed_ms": _speed(froude),
                 "omega_e_rads": _sea_frequency(k_es[i], _speed(froude))[0],
                 "omega_rads": _sea_frequency(k_es[i], _speed(froude))[1],
                 "measured_lift": data["lift_amplitude"][key][i],
                 "measured_drag": data["drag_amplitude"][key][i],
                 "measured_phase_deg": data["lift_phase_deg"][key][i], "runs": {}}
                for i in indexes]
        for run in runs:
            sea_surface, free_surface = run.split("/")
            start = time.perf_counter()
            sim = _build(froude, sea_surface, free_surface, "warp", store)
            build_s = time.perf_counter() - start
            for row in rows:
                found = _p2_point(sim, froude, row["k_e"])
                found["build_s"] = build_s
                found["lift_error"] = found["lift"] / row["measured_lift"] - 1.0
                found["drag_error"] = found["drag"] / row["measured_drag"] - 1.0
                row["runs"][run] = found
                print(f"p2: Fn {froude} k_e {row['k_e']} {run}: lift {found['lift']:.4f} "
                      f"(measured {row['measured_lift']}, {100 * found['lift_error']:+.2f} %), "
                      f"drag {found['drag']:.5f} (2 w_e {found['drag_2']:.5f}), phase "
                      f"{found['phase_deg']:.2f} deg, {found['steps']} steps "
                      f"{found['wall_s']:.1f} s, preconditioner lines "
                      f"{found['preconditioner_lines']} ({found['preconditioner_steps']} "
                      f"steps)", flush=True)
        points += rows
    return {"points": points, "band": P2_BAND, "banded_froude": P2_BANDED_FROUDE,
            "banded_run": P2_DEFAULT_RUN, **p2_verdict(points),
            "settings": _settings(), "source": data["source"]}


def p2_verdict(points: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The verdict of the exit band from the points of P2: `worst_lift_error`, the signed
    `lift_error` of the run `P2_DEFAULT_RUN` at `P2_BANDED_FROUDE` with the largest magnitude
    (None with no such point), its `worst_k_e`, and `pass`: its magnitude is in `P2_BAND`."""
    banded = [(r["runs"][P2_DEFAULT_RUN]["lift_error"], r["k_e"]) for r in points
              if r["chord_froude"] == P2_BANDED_FROUDE and P2_DEFAULT_RUN in r["runs"]]
    if not banded:
        return {"worst_lift_error": None, "worst_k_e": None, "pass": False}
    worst, k_e = max(banded, key=lambda pair: abs(pair[0]))
    return {"worst_lift_error": worst, "worst_k_e": k_e, "pass": abs(worst) <= P2_BAND}


def _settings() -> dict[str, Any]:
    return {"chord_m": CHORD_M, "aspect_ratio": ASPECT_RATIO, "area_m2": AREA_M2,
            "chordwise": CHORDWISE, "spanwise": SPANWISE, "wake_chords": WAKE_CHORDS,
            "density_kgm3": DENSITY_KGM3, "te_fraction": TE_FRACTION, "periods": PERIODS,
            "g_ms2": G_MS2, "dt": "c / (8 U)"}


# P3


def _set_sea_moves_wake(sim: Any, moves: bool) -> None:
    """The private seam of P3: the flow settings of the reference engine of `sim` with
    `sea_moves_wake` = `moves` (`hs.Solve` has no such setting). It reads and writes the private
    attribute `sim._engine._settings`."""
    engine = sim._engine
    engine._settings = dataclasses.replace(engine._settings, sea_moves_wake=moves)


def _p3_case() -> tuple[float, Any, float, float]:
    """The speed, the beam sea, its frequency (Hz) and its amplitude (m) of P3."""
    speed = _speed(P3_FROUDE)
    k_e = _data()["k_e"][f"{P3_FROUDE:g}"][P3_K_E_INDEX]
    _, omega = _sea_frequency(k_e, speed)
    amplitude_m = P3_AMPLITUDE_C * CHORD_M
    sea = hs.Sea.regular(height_m=2.0 * amplitude_m, period_s=2.0 * math.pi / omega,
                         from_deg=0.0)
    return speed, sea, omega / (2.0 * math.pi), amplitude_m


def _check_seam(store: Path) -> dict[str, Any]:
    """The seam works: `SEAM_STEPS` steps through the seam with True are bit-equal to a build
    with no change, and with False they differ."""
    speed, sea, _, _ = _p3_case()
    duration = (SEAM_STEPS - 1) * _solve(P3_FROUDE, "plane", "none", "reference", store)[1].dt_s
    found = {}
    for label, moves in (("untouched", None), ("true", True), ("false", False)):
        sim = _build(P3_FROUDE, "plane", "none", "reference", store)
        if moves is not None:
            _set_sea_moves_wake(sim, moves)
        result, _ = _march(sim, speed, sea, P3_HEADING_DEG, P3_DEPTH_C * CHORD_M, duration)
        found[label] = np.asarray(result.total_wrench_body)
    same = bool(np.array_equal(found["untouched"], found["true"]))
    differs = float(np.max(np.abs(found["false"] - found["true"])))
    if not same or differs == 0.0:
        raise ValueError(f"the seam of P3 does not work: True bit-equal {same}, the largest "
                         f"difference with False {differs} N")
    return {"steps": SEAM_STEPS, "true_bit_equal": same, "false_largest_difference_n": differs}


def p3_wake(store: Path) -> dict[str, Any]:
    """P3: two runs on the reference engine, the sea moves the wake or not; the relative change
    of the lift and drag amplitudes at the frequency of the sea (a beam sea: no change of
    frequency)."""
    seam = _check_seam(store)
    speed, sea, frequency, amplitude_m = _p3_case()
    runs: dict[str, Any] = {}
    for label, moves in (("sea_moves_wake", True), ("wake_not_moved", False)):
        sim = _build(P3_FROUDE, "plane", "none", "reference", store)
        _set_sea_moves_wake(sim, moves)
        result, wall = _march(sim, speed, sea, P3_HEADING_DEG, P3_DEPTH_C * CHORD_M,
                              PERIODS / frequency)
        fit = _amplitudes(result, frequency, amplitude_m)
        lines = list(texts(_new_lines(result)))
        runs[label] = {"lift_n": abs(fit["lift"]), "drag_n": abs(fit["drag"]),
                       "drag_2_n": abs(fit["drag_2"]),
                       "lift_phase_deg": _phase_deg(fit["lift"], fit["height"]),
                       "steps": len(result.time_s), "wall_s": wall,
                       "step_ms": 1e3 * wall / len(result.time_s), "health": lines}
        print(f"p3: {label}: lift {abs(fit['lift']):.6g} N, drag {abs(fit['drag']):.6g} N "
              f"(2 w {abs(fit['drag_2']):.6g} N), {len(result.time_s)} steps {wall:.1f} s",
              flush=True)
    moved, still = runs["sea_moves_wake"], runs["wake_not_moved"]
    return {"runs": runs, "seam": seam,
            "lift_change": still["lift_n"] / moved["lift_n"] - 1.0,
            "drag_change": still["drag_n"] / moved["drag_n"] - 1.0,
            "drag_2_change": still["drag_2_n"] / moved["drag_2_n"] - 1.0,
            "source_change": P3_SOURCE_CHANGE, "chord_froude": P3_FROUDE, "speed_ms": speed,
            "k_e_of_the_period": _data()["k_e"][f"{P3_FROUDE:g}"][P3_K_E_INDEX],
            "omega_rads": 2.0 * math.pi * frequency, "amplitude_m": amplitude_m,
            "depth_m": P3_DEPTH_C * CHORD_M, "heading_deg": P3_HEADING_DEG,
            "settings": _settings()}


# F1 and S2


def _wake_on_plane(groups: Sequence[Group]) -> dict[str, int]:
    """The groups of `WAKE_ON_PLANE`: their count, the steps that they cover (the sum of their
    `count`) and the largest count of free wake nodes of one step (the largest number of the
    worst lines). `Group.count` is a count of lines; it is the count of steps because a condition
    has one line at a step."""
    found = _of_kind(groups, WAKE_ON_PLANE_KIND)
    return {"lines": len(found), "steps": sum(group.count for group in found),
            "largest": max((int(group.line.number) for group in found
                            if group.line.number is not None), default=0)}


def _above_sea(groups: Sequence[Group]) -> dict[str, int]:
    """The group of `POINT_ABOVE_SEA_STEP` of a march (one condition): the steps that it covers
    and the largest count of fit points of one step (the number of the worst line); 0 and 0 with
    no line. `Group.count` is a count of lines; it is the count of steps because a condition has
    one line at a step."""
    found = _of_kind(groups, POINTS_ABOVE_SEA_KIND)
    if len(found) > 1:
        raise ValueError(f"a march with {len(found)} groups of points above the sea, not one")
    if not found:
        return {"steps": 0, "largest": 0}
    group = found[0]
    return {"steps": group.count, "largest": int(group.line.number or 0)}


def _f1_run(result: Any, heading_deg: float, steps: int, wall: float) -> dict[str, Any]:
    """The record of one march of F1 at `heading_deg` that has to make `steps` steps. The health
    of the lines of `_new_lines` has the two forms of `Result.document()` (design 19.46, D6):
    `health`, the text of each group, and `health_lines`, the document of each group. The mean
    and the rms are for `time_s >= F1_FROM_S`; the rms is that of the value minus its mean."""
    from hydrosandbox.solver.device.step import SOLVE_RESIDUAL_KIND  # imports Warp

    assert SOLVE_RESIDUAL_KIND.name in _COUNTED_KINDS, "_COUNTED_KINDS has another residual name"
    time_s = np.zeros(0) if result.time_s is None else np.asarray(result.time_s)
    lines = _new_lines(result)
    groups = grouped(lines)
    count, again = _preconditioner(groups)
    window = time_s >= F1_FROM_S
    mean = rms = None
    if window.any():
        wrench = np.asarray(result.total_wrench_body)[window]
        mean = wrench.mean(axis=0)
        rms = np.sqrt(np.mean((wrench - mean) ** 2, axis=0))
    miss = (None if result.sea is None or not len(time_s)
            else float(np.max(result.sea.plane_miss_m)))
    return {"heading_deg": heading_deg, "steps": len(time_s), "fault": len(time_s) != steps,
            "health": list(texts(lines)),
            "health_lines": [group.document() for group in groups],
            "ran_again": {"lines": count, "steps": again},
            "wake_on_plane": _wake_on_plane(groups), "above_sea": _above_sea(groups),
            "residual_lines": sum(group.count for group in _of_kind(groups, SOLVE_RESIDUAL_KIND)),
            "mean": mean, "rms": rms, "plane_miss_m": miss,
            "step_time_s": result.step_time_s, "wall_s": wall}


def f1_minipoc(store: Path, kept: Path, duration_s: float = F1_DURATION_S) -> dict[str, Any]:
    """F1: the MiniPOC trimmed in calm water at `F1_SPEED_MS` and `MINIPOC_HEIGHT_M`, then held at
    the trim (`hs.Prescribed` at the velocities, the angles and the pose of the trim) for
    `duration_s` in `F1_SEA` at each heading of `F1_HEADINGS`. The MiniPOC is that of
    `validate_free_surface._minipoc` (lift `"factors"`, `"wave"`, the Warp engine, the wave table
    in `store`). The craft file has `tables="kept"`, so the build needs a store with a folder:
    `kept`, with the kind `drag_table` only on disk; a trim and a case result stay in memory, so
    no march is read back from an earlier run. A `duration_s` other than
    `F1_DURATION_S` is for a trial only. A march that stops early is a record (`fault`), not an
    error."""
    start = time.perf_counter()
    sim, craft, _, _, problem = _minipoc(kept, "wave", False, lift="factors",
                                         on_disk=("drag_table",), tables=store)
    trim = _minipoc_trim(problem, craft, F1_SPEED_MS, "wave")
    build_and_trim_s = time.perf_counter() - start
    pitch = float(trim[hs.flight.pitch])
    motion, angles = _trim_motion(trim), dict(trim.angles)
    pose = _pose(MINIPOC_HEIGHT_M, pitch)
    steps = math.floor(duration_s / sim.solve.dt_s + 1e-9) + 1
    runs = []
    for heading in F1_HEADINGS:
        case = hs.Prescribed(motion, angles, duration_s=duration_s, sea=F1_SEA,
                             heading_deg=heading, pose=pose)
        began = time.perf_counter()
        result = sim.prescribed(case)
        run = _f1_run(result, heading, steps, time.perf_counter() - began)
        runs.append(run)
        print(f"f1: heading {heading:g} deg: {run['steps']} steps, fault {run['fault']}, ran "
              f"again {run['ran_again']}, wake on plane {run['wake_on_plane']}, above sea "
              f"{run['above_sea']}, residual lines {run['residual_lines']}, plane miss "
              f"{run['plane_miss_m']}, step {1e3 * run['step_time_s']:.2f} ms, "
              f"{run['wall_s']:.1f} s", flush=True)
    return {"runs": runs, "pass": not any(run["fault"] for run in runs),
            "speed_ms": F1_SPEED_MS, "height_m": MINIPOC_HEIGHT_M, "pitch_rad": pitch,
            "trim_health": list(trim.health), "duration_s": duration_s, "from_s": F1_FROM_S,
            "dt_s": sim.solve.dt_s,
            "sea": {"components": len(F1_SEA), "significant_height_m":
                    F1_SEA.significant_height_m, "systems": repr(F1_SEA.systems),
                    "seed": F1_SEA.seed, "digest": F1_SEA.digest},
            "build_and_trim_s": build_and_trim_s}


# The page


def _f(value: Any, digits: int = 4) -> str:
    """A computed `value` with `digits` significant digits, the zeros at the end kept (so each
    value of a column has the same count of digits); None gives "-"."""
    if value is None:
        return "-"
    return f"{value:#.{digits}g}"


def _given(value: float) -> str:
    """An input value (a `k_e` or a point read from the figure) with at most 4 significant
    digits and no zero added at the end: the digits of the data file, no more."""
    return f"{value:.4g}"


def _pct(value: float) -> str:
    return f"{100 * value:+.1f} %"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header),
            *("| " + " | ".join(row) + " |" for row in rows), ""]


def _wrap(text: str) -> list[str]:
    """One paragraph of the page in lines of at most `PAGE_WIDTH` characters."""
    return textwrap.wrap(text, PAGE_WIDTH, break_long_words=False, break_on_hyphens=False)


def _item(text: str) -> list[str]:
    """One item of a list of the page, its lines after the first indented by two spaces."""
    return textwrap.wrap(text, PAGE_WIDTH, initial_indent="- ", subsequent_indent="  ",
                         break_long_words=False, break_on_hyphens=False)


def _wave_table_lines(table: dict[str, Any] | None) -> list[str]:
    """The sentence of the field `wave_table` of P2 (no line when the record has no such
    field)."""
    if not table:
        return []
    return [*_wrap(f"Wave table of the `\"wave\"` runs: `{table['file']}`, key "
                   f"`{table['key']}` (read at the run)."), ""]


P1_ROWS = (("0.05", "1508", "0.999459 (-0.054 %)", "-0.903"),
           ("0.10", "754", "0.998962 (-0.104 %)", "-0.907"),
           ("0.20", "377", "0.997788 (-0.221 %)", "-0.911"),
           ("0.30", "252", "0.996452 (-0.355 %)", "-0.900"))
"""The P1 table of the page: k_e, steps, the sea over the heave amplitude, the phase (degrees).
Typed from the run of 2026-12-31 (the far wake; the run of task 9 differs by 3.6e-6 at most in the
ratio); `tests/validation/test_sea_bands.py` checks it against each run
of P1 to these digits."""


def _p1_section() -> list[str]:
    return [
        "## P1: a long head sea against a heave", "",
        "The case (spec 8; SOURCE of the equivalence `faltinsen2005` section 6.12): the 2-D",
        "stand-in of `test_unsteady_bands.py` (aspect ratio 2000, chord 0.1 m, 8 x 1 rings),",
        "`free_surface=\"none\"`, `sea_surface=\"calm\"`, 10 chords below calm water, in a",
        "regular head sea 100 chords long. The orbital speed at the foil is 0.005 U. The lift",
        "in the sea is compared with the lift of the same foil in a heave of the same encounter",
        "frequency and the same normal velocity amplitude. Bands: 2 % in amplitude, 2 degrees",
        "in phase. The values are those of the run of 2026-12-31 (with the far wake); P1 is not in",
        "`sea.json`. The two engines agree to 1e-5 degrees and 1e-7 in the ratio.", "",
        ("Command: `pixi run pytest tests/validation/test_sea_bands.py -q -s -m "
        "validation_slow`"), "",
        *_table(["k_e", "steps", "sea / heave amplitude", "phase (deg)"], P1_ROWS),
        "Stated limit: the phase difference is -0.90 to -0.91 degrees at each k_e. It is equal",
        "to `k_w c / 4` for this sea of 100 chords: the sea moves over the chord, a heave does",
        "not. With the phase reference at the 3/4 chord the difference is at most 0.011",
        "degrees (a probe on the same runs; measured, no source). The check keeps the",
        "mid-chord reference of the design and no correction.", ""]


def _p2_tables(p2: dict[str, Any]) -> list[str]:
    out: list[str] = []
    froudes = sorted({r["chord_froude"] for r in p2["points"]})
    for froude in froudes:
        rows = [r for r in p2["points"] if r["chord_froude"] == froude]
        lift, drag, phase, health = [], [], [], []
        for r in rows:
            runs = r["runs"]
            lift.append([_given(r["k_e"]), _given(r["measured_lift"]),
                         *(f"{_f(runs[k]['lift'])} ({_pct(runs[k]['lift_error'])})"
                           for k in P2_RUNS)])
            drag.append([_given(r["k_e"]), _given(r["measured_drag"]),
                         *(f"{_f(runs[k]['drag'], 3)} ({_f(runs[k]['drag_2'], 3)})"
                           for k in P2_RUNS)])
            phase.append([_given(r["k_e"]), _given(r["measured_phase_deg"]),
                          *(f"{runs[k]['phase_deg']:.1f}" for k in P2_RUNS)])
            health.append([_given(r["k_e"]), str(runs[P2_DEFAULT_RUN]["steps"]),
                           *(f"{runs[k]['preconditioner_lines']} / "
                             f"{runs[k]['preconditioner_steps']} / {len(runs[k]['health'])}"
                             for k in P2_RUNS)])
        header = ["k_e", "measured", *P2_RUNS]
        banded = " (the band is on the run plane/wave)" if froude == p2["banded_froude"] else ""
        out += [f"### Fn_c {froude:g}", "",
                *_wrap(f"Lift amplitude `C_ZA / (2 zeta_a / c)` and its difference to the "
                       f"measured point{banded}:"), "", *_table(header, lift),
                *_wrap("Drag amplitude `C_XA / (2 zeta_a / c)` at the encounter frequency (in "
                       "brackets: at two times the encounter frequency, a diagnostic):"), "",
                *_table(header, drag),
                *_wrap("Lift phase (degrees; positive: the lift maximum comes before the "
                       "maximum of the sea height at the body origin, the lift positive up):"),
                "", *_table(header, phase),
                *_wrap("Health: groups of the preconditioner lines (one for each condition) / "
                       "steps that ran again / all groups of the march:"), "",
                *_table(["k_e", "steps", *P2_RUNS], health)]
    return out


def _p2_section(p2: dict[str, Any]) -> list[str]:
    verdict = "PASS" if p2["pass"] else "MISS"
    version = p2["version"]
    lines = sorted({line for r in p2["points"] for run in r["runs"].values()
                    for line in run["health"]})
    return [
        "## P2: a shallow foil in a regular head sea (walree1999 Fig. 5.33)", "",
        "SOURCE: `walree1999` section 5.3, Fig. 5.33 a, b, c: the points measured by Wilson",
        "(1983), read from the figure images of the corpus",
        "(`tests/validation/data/walree1999_fig533.json`, with the definitions and the",
        "reading uncertainty in its `source` block). The case: a rectangular foil of aspect",
        "ratio 6, 8 x 16 rings, zero mean incidence, no strut, the body origin (the quarter",
        "chord) 0.5 chord below calm water, a regular head sea of amplitude 0.22 chord, chord",
        f"{CHORD_M:g} m (the case is fixed by the ratios), on the Warp engine. `k_e = omega_e c",
        "/ (2 U)` with `omega_e = omega (1 + omega U / g)` (eq. 5.10). `C = F / (0.5 rho U^2",
        "S)` with S the planform area (eq. 5.1); lift is `-Fz` and drag `-Fx` of the body. Each",
        "run lasts 3 encounter periods. The lift amplitude, the drag amplitude and the phase",
        "are read by a least-squares fit at the encounter frequency on the LAST encounter",
        "period (`validation/measure.py` `harmonic`, as P1 and `test_unsteady_bands.py`), not",
        "from the largest value. Wake 75 chords, `te_fraction` 0.2, density 1025 kg/m^3.", "",
        *_wrap(f"Exit band (D2): the lift amplitude of the run plane/wave within "
               f"{100 * p2['band']:g} % of each measured point at Fn_c {p2['banded_froude']:g}. "
               f"Largest difference: {_pct(p2['worst_lift_error'])} at k_e "
               f"{p2['worst_k_e']:g} (its magnitude is compared with the band). Verdict: "
               f"**{verdict}**."), "",
        *_wrap(f"Run: commit {version['commit']}, {version['date']}, GPU {version['gpu']}, "
               f"Warp {version['warp']}, {p2['wall_s']:.0f} s."), "",
        *_wave_table_lines(p2.get("wave_table")),
        *_p2_tables(p2),
        "The texts of the health lines of the P2 runs (each one time):", "",
        *(f"- `{line}`" for line in lines), ""]


def _p3_section(p3: dict[str, Any]) -> list[str]:
    moved, still = p3["runs"]["sea_moves_wake"], p3["runs"]["wake_not_moved"]
    rows = [["lift (N)", _f(moved["lift_n"], 6), _f(still["lift_n"], 6),
             f"{100 * p3['lift_change']:+.4f} %"],
            ["drag (N), omega", _f(moved["drag_n"], 6), _f(still["drag_n"], 6),
             f"{100 * p3['drag_change']:+.4f} %"],
            ["drag (N), 2 omega", _f(moved["drag_2_n"], 6), _f(still["drag_2_n"], 6),
             f"{100 * p3['drag_2_change']:+.4f} %"]]
    version = p3["version"]
    return [
        "## P3: the sea moves the wake or not", "",
        *_wrap("The same foil with `free_surface=\"none\"`, the body origin 2 chords below calm "
               f"water, a regular beam sea (heading {p3['heading_deg']:g} degrees) of "
               f"amplitude 0.5 chord, Fn_c {p3['chord_froude']:g}, on the reference engine. The "
               f"period: the sea of k_e {p3['k_e_of_the_period']:g} at Fn_c 3.66 of the data "
               f"file (omega {p3['omega_rads']:.4f} rad/s), the longest sea of that Froude "
               "number. Two runs: the sea moves the wake (`FlowSettings.sea_moves_wake` True, "
               "the default) or not (False; the setting goes to the engine through a private "
               "seam of the script). A beam sea has no change of frequency: the fit is at "
               "omega, on the last of 3 periods. `walree1999` Table 5.6 gives "
               f"{100 * p3['source_change']:g} % (a record, no band)."), "",
        *_wrap(f"The seam: {p3['seam']['steps']} steps through the seam with True are bit-equal "
               "to a build with no change; with False the largest difference of the wrench is "
               f"{p3['seam']['false_largest_difference_n']:.3g} N."), "",
        *_table(["amplitude", "sea moves the wake", "wake not moved", "change"], rows),
        *_wrap(f"Run: commit {version['commit']}, {version['date']}, {moved['steps']} steps for "
               f"each run, {moved['step_ms']:.0f} ms a step, {p3['wall_s']:.0f} s in all. No "
               "run of P3 reads a wave table."), ""]


_COUNTED_KINDS = frozenset({
    PRECONDITIONER_MADE_AGAIN_KIND.name, WAKE_ON_PLANE_KIND.name, POINTS_ABOVE_SEA_KIND.name,
    "solve_residual"})
"""The names of the kinds that the columns of F1 count; `_f1_other_lines` lists the others.
The last is `solver.device.step.SOLVE_RESIDUAL_KIND`; its module imports Warp, and this script
is imported by the record test, so the kind is not imported here."""


def _f1_other_lines(runs: Sequence[dict[str, Any]]) -> list[str]:
    """The health lines of the F1 marches that no column counts: each text one time (the text
    function `texts` with no step words, on the line of each group document of the record), and
    the headings that have it. The groups are read by the name of their kind."""
    found: dict[str, list[str]] = {}
    for run in runs:
        heading = f"{run['heading_deg']:g}"
        for group in run["health_lines"]:
            if group["kind"] in _COUNTED_KINDS:
                continue
            (text,) = texts((HealthLine.from_document(group),), steps=False)
            headings = found.setdefault(text, [])
            if heading not in headings:
                headings.append(heading)
    return [f"- `{text}` (headings {', '.join(headings)})" for text, headings in found.items()]


def _load_words(version: dict[str, Any]) -> str:
    """The sentence of the load average of the machine at the start of the run (the record field
    `version.load_average`), or no words when the record has no such field."""
    load = version.get("load_average")
    if not load:
        return ""
    return (" The load average of the machine at the start of the run (1, 5 and 15 minutes): "
            f"{' / '.join(f'{value:.2f}' for value in load)}; the times of this section are "
            "measured under this load.")


def _f1_section(f1: dict[str, Any]) -> list[str]:
    runs = f1["runs"]
    version, sea = f1["version"], f1["sea"]
    rows = [[f"{run['heading_deg']:g}", str(run["steps"]), "yes" if run["fault"] else "no",
             f"{run['ran_again']['lines']} / {run['ran_again']['steps']}",
             " / ".join(str(run["wake_on_plane"][key]) for key in ("lines", "steps", "largest")),
             f"{run['above_sea']['steps']} / {run['above_sea']['largest']}",
             str(run["residual_lines"]), str(len(run["health_lines"])),
             _f(run["plane_miss_m"], 3), f"{1e3 * run['step_time_s']:.2f}"] for run in runs]
    names = ("Fx (N)", "Fy (N)", "Fz (N)", "Mx (N m)", "My (N m)", "Mz (N m)")

    def values(key: str) -> list[list[str]]:
        return [[f"{run['heading_deg']:g}",
                 *(["-"] * 6 if run[key] is None else [f"{v:.4g}" for v in run[key]])]
                for run in runs]

    return [
        "## F1 and S2: the MiniPOC held at its calm trim in a sea", "",
        *_wrap("The case (spec 8): the MiniPOC (`vessels/minipoc/minipoc.py`, lift `\"factors\"`, "
               "`free_surface=\"wave\"`, the Warp engine), trimmed in calm water at "
               f"{f1['speed_ms']:g} m/s and the ride height {f1['height_m']:g} m (pitch "
               f"{f1['pitch_rad']:.4f} rad), then held at the trim: a prescribed march at the "
               "velocities, the joint and flap angles and the pose of the trim for "
               f"{f1['duration_s']:g} s (step {1e3 * f1['dt_s']:g} ms). The sea: one wind sea, "
               f"Hs {sea['significant_height_m']:g} m, Tp 2.5 s, from 0 degrees, seed "
               f"{sea['seed']}, {sea['components']} components (digest `{sea['digest']}`). The "
               "heading is that of the body x axis: 0 degrees is a head sea, 180 a following "
               "sea. F1 is not a flight: the MiniPOC has no controller before stage 7."), "",
        *_wrap("The health lines of the calm trim (the record field `trim_health`; the trim is "
               "made in calm water, before the marches):"), "",
        *(f"- `{line}`" for line in f1["trim_health"]), "",
        *_wrap("F1 passes when no march has a fault (it ended before its last step). Verdict: "
               f"**{'PASS' if f1['pass'] else 'MISS'}**. S2 is the columns `ran again` and "
               "`wake on plane`: reported, no band."), "",
        *_wrap(f"Run: commit {version['commit']}, {version['date']}, GPU {version['gpu']}, "
               f"Warp {version['warp']}, {f1['wall_s']:.0f} s (the build and the trim "
               f"{f1['build_and_trim_s']:.0f} s). Each value and each time of this section is "
               f"measured, in one run on one machine.{_load_words(version)}"), "",
        *_wave_table_lines(f1.get("wave_table")),
        *_wrap("Columns: `ran again`: the groups of the preconditioner lines (one for each "
               "condition) / the steps that ran again with a new preconditioner. `wake on plane`: "
               "the groups / the steps / the largest "
               "count of free wake nodes of one step put on the plane. `above sea`: the steps / "
               "the largest count of fit points of one step above the local sea and below the "
               "plane (the lines `POINT_ABOVE_SEA_STEP` of the march, one group). `residual`: the "
               "steps with a line outside the solve band. `lines`: all groups of the march: "
               "one for each condition; no build note but the line of the steady wave part in "
               "unsteady motion. `plane miss`: the largest miss of the plane at the fit points. "
               "`step`: the mean wall time of one flow step."), "",
        *_table(["heading (deg)", "steps", "fault", "ran again", "wake on plane", "above sea",
                 "residual", "lines", "plane miss (m)", "step (ms)"], rows),
        *_wrap(f"The total wrench of the body for `time_s >= {f1['from_s']:g}` s (designer: the "
               "first 2 s hold the start state of the march). The rms is that of the value "
               "minus its mean. The total of a prescribed march is the flow loads and the host "
               "drag terms only (the section drag, the junction drag, the pod drag, the strut "
               "drag at the waterline): it has no "
               "weight, no buoyancy and no thrust, so it is not a balance."), "",
        "Mean:", "", *_table(["heading (deg)", *names], values("mean")),
        "Rms:", "", *_table(["heading (deg)", *names], values("rms")),
        *_wrap("The other health lines of the marches (each text one time, with no step text; "
               "a number in a text is that of the worst step of its condition):"), "",
        *_f1_other_lines(runs), ""]


def _drag_ratios(record: dict[str, Any]) -> tuple[str, bool]:
    """The text of the ratio of the drag fit at 2 omega_e to the fit at omega_e over the runs of
    P2: its two ends and the runs that give them; and True when there is a ratio and the fit at
    2 omega_e is the larger fit in each run. A run with a drag fit of 0 has no ratio (no
    division): the text counts it."""
    runs = [(run["drag_2"] / run["drag"], r["chord_froude"], r["k_e"], name)
            for r in record.get("p2", {}).get("points", []) for name, run in r["runs"].items()
            if run["drag"] != 0.0]
    zero = sum(run["drag"] == 0.0 for r in record.get("p2", {}).get("points", [])
               for run in r["runs"].values())
    with_zero = (f"; {zero} {'run has' if zero == 1 else 'runs have'} a drag fit of 0 at "
                 "omega_e: no value" if zero else "")
    if not runs:
        return f"no value{with_zero}", False
    low, high = min(runs), max(runs)
    above = sum(ratio > 1.0 for ratio, *_ in runs)
    return (f"the fit at 2 omega_e is {low[0]:.0f} (Fn_c {low[1]:g}, k_e {low[2]:g}, run "
            f"{low[3]}) to {high[0]:.0f} (Fn_c {high[1]:g}, k_e {high[2]:g}, run {high[3]}) "
            f"times the fit at omega_e; it is the larger fit in {above} of the {len(runs)} "
            f"{'run' if len(runs) == 1 else 'runs'} of P2{with_zero}"), above == len(runs)


def _limits(record: dict[str, Any]) -> list[str]:
    ratios, second_order = _drag_ratios(record)
    claim = ("the X force of the lattice is mostly of the second order in the sea"
             if second_order else "the X force of the lattice was fitted at omega_e and at "
             "2 omega_e")
    return [
        "## Stated limits", "",
        "- At Fn_c 1.22 the steady wave part is below its stated range (the wave table and",
        "  the low speed of k0, free-surface design 12): the health lines name each clamped",
        "  read. The values at Fn_c 1.22 are a record.",
        "- The report of Wilson (1983) is not in the corpus. The points are read from the",
        "  figures of `walree1999`; the mean incidence, the chord and the speed of the tests",
        "  are not stated there. The phase reference of the figure (the point of the foil",
        "  where the sea height is taken, the sense of a positive Z) is not stated: the phase",
        "  here is against the sea height at the body origin, the lift positive up, with no",
        "  band and no claim of agreement.",
        "- A miss cannot be given to the sea alone: the march, the image, the steady wave part",
        "  in a march (a stated limit of stage 5), the mesh and the measurement are in each",
        "  value.",
        "- In the lattice a symmetric section is its flat camber line: the thickness of",
        "  NACA 64A010 is not modelled (the computation of `walree1999` is a lattice on the",
        "  camber surface too).",
        "- The drag: the source does not state which harmonic the axis `C_XA` of Fig. 5.33a",
        "  is (`walree1999` section 5.3: the drag was got \"by subtracting an assumed viscous",
        "  drag from the total measured resistance\", and \"No reliable phase angle",
        "  information for the drag could be obtained from the experiments\"). The record",
        "  gives the two fits (at the encounter frequency and at two times it) with no claim.",
        "  The lattice has no viscous drag (no section tables).",
        *_item(f"At zero mean incidence {claim}: measured in this record ({ratios}), no "
               "source. The `drag_error` of the record is against the fit at omega_e: a "
               "reported value, not a miss."),
        "- The phase: the thesis says of Fig. 5.33c \"No explanation is found for the large",
        "  deviation of the phase angle of the lift force for the higher Froude number case\"",
        "  (`walree1999` section 5.3): its own computation differs from the measured phase",
        "  there. No claim of agreement with either.", ""]


def page(record: dict[str, Any]) -> str:
    """The page of the record (made from the record file only)."""
    out = ["# The sea: validation record (stage 6, plans B and C)", "",
           "Made by `scripts/validate_sea.py` from `docs/validation/sea.json`. Do not edit: run",
           "the script with `--page`. A band that fails stays as it is.", "",
           "Commands:", "",
           "```",
           "nvidia-smi --query-gpu=memory.free --format=csv",
           "systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \\",
           "    pixi run python scripts/validate_sea.py",
           "pixi run pytest tests/validation/test_sea_record.py -q",
           "```", "", *_p1_section()]
    if "p2" in record:
        out += _p2_section(record["p2"])
    if "p3" in record:
        out += _p3_section(record["p3"])
    if "f1" in record:
        out += _f1_section(record["f1"])
    out += _limits(record)
    return "\n".join(out).rstrip() + "\n"


def _wave_table(store: Path) -> dict[str, Any]:
    """The wave table that the `"wave"` runs of P2 and F1 read: the file name in `store` and the
    key that the file holds (`wave_table.stored_key`; None with no file), read at the run."""
    path = store / wave_table.DEFAULT_FILE.name
    return {"file": path.name, "key": wave_table.stored_key(path), "key_read_at": "march"}


def _plain(value: Any) -> Any:
    """`value` with the numpy scalars and arrays as Python numbers and lists (for JSON)."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    if isinstance(value, np.ndarray):
        return _plain(value.tolist())
    if isinstance(value, np.generic):
        return value.item()
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--parts", nargs="+", choices=PARTS, default=list(PARTS))
    parser.add_argument("--store", type=Path, default=wave_table.cache_folder())
    parser.add_argument("--kept", type=Path, default=KEPT)
    parser.add_argument("--record", type=Path, default=None)
    parser.add_argument("--probe", nargs=2, default=None, metavar=("FROUDE", "INDEX"))
    parser.add_argument("--page", action="store_true")
    parser.add_argument("--verdict", action="store_true")
    args = parser.parse_args(argv)
    if args.verdict:
        record = json.loads(RECORD.read_text())
        record["p2"].update(p2_verdict(record["p2"]["points"]))
        _write(RECORD, record)
        PAGE.write_text(page(json.loads(RECORD.read_text())))
        return 0
    if args.page:
        PAGE.write_text(page(json.loads(RECORD.read_text())))
        return 0
    probe = None if args.probe is None else (float(args.probe[0]), int(args.probe[1]))
    if probe is not None and args.record is None:
        parser.error("--probe writes a test file only: give --record")
    table = args.store / wave_table.DEFAULT_FILE.name
    if {"p2", "f1"} & set(args.parts) and not table.exists():
        parser.error(f"no full wave table {table}: make it with "
                     "`pixi run python scripts/make_wave_table.py --grid full` (minutes)")
    _check_phase_sign()
    out = RECORD if args.record is None else args.record
    record: dict[str, Any] = json.loads(out.read_text()) if out.exists() else {}
    run = {**_version(), "warp": importlib.metadata.version("warp-lang")}
    makers: dict[str, Callable[[], dict[str, Any]]] = {
        "p2": lambda: p2_walree(args.store, probe),
        "p3": lambda: p3_wake(args.store),
        "f1": lambda: f1_minipoc(args.store, args.kept),
    }
    failed = []
    for part in PARTS:
        if part not in args.parts:
            continue
        start = time.perf_counter()
        try:
            record[part] = _plain(makers[part]())
            record[part]["wall_s"] = time.perf_counter() - start
            record[part]["version"] = run
            record[part]["probe"] = probe is not None
            record[part]["wave_table"] = (_wave_table(args.store) if part in ("p2", "f1")
                                          else None)
        except Exception:  # noqa: BLE001 - each failed part is named at the end
            traceback.print_exc()
            failed.append(part)
            continue
        print(f"{part}: done in {time.perf_counter() - start:.1f} s", flush=True)
        _write(out, record)
    _write(out, record)
    if args.record is None:
        PAGE.write_text(page(json.loads(RECORD.read_text())))
    if failed:
        print(f"failed parts: {failed}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
