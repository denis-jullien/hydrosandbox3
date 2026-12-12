"""Make the record of the sea checks P2 and P3 (plan B of stage 6, task 10; spec 8) in
`docs/validation/sea.json`, and the page `docs/validation/sea.md` from that file.

Run it as one heavy job (house rules: read the free GPU memory first, leave 1 GB):

    nvidia-smi --query-gpu=memory.free --format=csv
    systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \\
        pixi run python scripts/validate_sea.py

Options:

- `--parts p2 p3`: run these parts only (default: both). The file keeps the parts that the run
  does not make.
- `--store FOLDER`: the folder of the kept full wave table `wave-<key>.npz` (default: the cache
  folder of `solver.wave_table`, `wave_table.DEFAULT_FILE`). The `"wave"` runs read the table
  there. The script gives no store of kept results to `hs.build`: a kept case is read back
  with no march, and the setting of P3 is not in the document of a case.
- `--record FILE`: write the record to `FILE` (default `RECORD`); with another file, no page.
- `--probe FROUDE INDEX`: P2 at one point only (the chord Froude number and the index of its
  k_e in the data file), the default surfaces only. Use it with `--record`; never for the
  record.
- `--page`: make the page from the record file again (no case runs).
- `--verdict`: compute the verdict of P2 (`p2_verdict`) again from the points of the record
  file, write it in the file and make the page (no case runs; fix round 1 of task 10: the
  worst difference became signed).
- `--remake`: make the record file and the page again from the points of the record file, with
  no case run (`remake`): the health texts of today (`RETEXTED`), the wave table of P2 (its key
  read from `--store`) and the field `remade` of each part. The values and the field `version`
  (the run that made them) do not change.

Each part of the record has `version` (the commit and the machine of its run) and
`wave_table`: for P2 the file name and the key of the wave table that its `"wave"` runs read
(`key_read_at`: "march", or "remake" when `--remake` read it from the store after the run);
for P3 None (no run reads a table).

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

The script reads two private attributes of `hs.Simulator`: `sim._engine._settings` (the seam
of P3, `_set_sea_moves_wake`) and `sim._build_health` (the build lines, which `_new_lines` takes
out of the health of a run). A change of either breaks this script, not the simulator; the
check of the seam (`_check_seam`) then fails.
"""

from __future__ import annotations

import argparse
import cmath
import dataclasses
import functools
import importlib.metadata
import json
import math
import re
import subprocess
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
from hydrosandbox.sea.spectrum import G_MS2
from hydrosandbox.sim.simulator import SEA_HOST_LOADS
from hydrosandbox.solver import wave_table
from hydrosandbox.solver.surface import PRECONDITIONER_LINE
from hydrosandbox.validation.measure import harmonic
from hydrosandbox.validation.wings import rectangular
from scripts.validate_lift import _version, _write

RECORD = ROOT / "docs" / "validation" / "sea.json"
PAGE = ROOT / "docs" / "validation" / "sea.md"
DATA_FILE = ROOT / "tests" / "validation" / "data" / "walree1999_fig533.json"
PARTS = ("p2", "p3")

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

RETEXTED = {
    ("sea: the strut drag at the waterline, the pods, the junctions and the propellers are "
     "those of calm water (the next plan)"): SEA_HOST_LOADS,
}
"""The health texts that the code changed after the run of the record, with no change of a
value, and the text of today (fix wave 2 of plan B, item S9: the end of `SEA_HOST_LOADS`).
`--remake` writes the text of today in the record."""
PAGE_WIDTH = 100
"""The longest line of text of the page; a table row and a quoted health line are longer."""

_STEP_RANGE = re.compile(r"^steps? (\d+)(?: to (\d+))?:")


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


def _new_lines(sim: Any, result: Any) -> list[str]:
    """The health lines of `result` that are not build lines of `sim` (it reads the private
    attribute `sim._build_health`)."""
    notes = set(sim._build_health)
    return [line for line in result.health if line not in notes]


def _preconditioner(lines: Sequence[str]) -> tuple[int, int]:
    """The count of `PRECONDITIONER_LINE` lines and of the steps that they cover (a line is
    "step n: ..." or "steps a to b: ..." for a run of steps)."""
    count = steps = 0
    for line in lines:
        if PRECONDITIONER_LINE not in line:
            continue
        count += 1
        found = _STEP_RANGE.match(line)
        if found is None:
            raise ValueError(f"a preconditioner line with no step: {line!r}")
        first = int(found.group(1))
        last = int(found.group(2) or first)
        steps += last - first + 1
    return count, steps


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
    lines = _new_lines(sim, result)
    count, steps = _preconditioner(lines)
    return {"lift": abs(fit["lift"]) / scale, "drag": abs(fit["drag"]) / scale,
            "drag_2": abs(fit["drag_2"]) / scale,
            "phase_deg": _phase_deg(fit["lift"], fit["height"]),
            "lift_n": abs(fit["lift"]), "drag_n": abs(fit["drag"]),
            "steps": len(result.time_s), "wall_s": wall,
            "plane_miss_m": float(np.max(result.sea.plane_miss_m)),
            "preconditioner_lines": count, "preconditioner_steps": steps,
            "health": lines}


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
        lines = _new_lines(sim, result)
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


# The page


def _f(value: Any, digits: int = 4) -> str:
    """`value` with `digits` significant digits, the zeros at the end kept (so each value of a
    column has the same count of digits); None gives "-"."""
    if value is None:
        return "-"
    return f"{value:#.{digits}g}"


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
    at = {"march": "at the run", "remake": "from the store by `--remake`, after the run"}
    return [*_wrap(f"Wave table of the `\"wave\"` runs: `{table['file']}`, key "
                   f"`{table['key']}` (read {at[table['key_read_at']]})."), ""]


def _remade(part: dict[str, Any]) -> list[str]:
    """The sentence of the field `remade` of a part (no line when the part has no such field)."""
    remade = part.get("remade")
    if not remade:
        return []
    tree = (f" with changes in {', '.join(remade['changed'] + remade['new'])}"
            if remade["changed"] or remade["new"] else "")
    return [*_wrap(f"Record made again with no run (`--remake`): commit {remade['commit']}"
                   f"{tree}, {remade['date']}. {remade['what']}"), ""]


P1_ROWS = (("0.05", "1508", "0.999458 (-0.054 %)", "-0.903"),
           ("0.10", "754", "0.998965 (-0.103 %)", "-0.907"),
           ("0.20", "377", "0.997788 (-0.221 %)", "-0.911"),
           ("0.30", "252", "0.996449 (-0.355 %)", "-0.900"))
"""The P1 table of the page: k_e, steps, the sea over the heave amplitude, the phase (degrees).
Typed from the run of task 9; `tests/validation/test_sea_bands.py` checks it against each run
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
        "in phase. The values are those of the run of task 9 (commit 885df2f); P1 is not in",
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
            lift.append([_f(r["k_e"]), _f(r["measured_lift"]),
                         *(f"{_f(runs[k]['lift'])} ({_pct(runs[k]['lift_error'])})"
                           for k in P2_RUNS)])
            drag.append([_f(r["k_e"]), _f(r["measured_drag"]),
                         *(f"{_f(runs[k]['drag'], 3)} ({_f(runs[k]['drag_2'], 3)})"
                           for k in P2_RUNS)])
            phase.append([_f(r["k_e"]), _f(r["measured_phase_deg"]),
                          *(f"{runs[k]['phase_deg']:.1f}" for k in P2_RUNS)])
            health.append([_f(r["k_e"]), str(runs[P2_DEFAULT_RUN]["steps"]),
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
                *_wrap("Health: lines of the preconditioner / steps that ran again / all lines "
                       "of the march:"), "",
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
        *_remade(p2),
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
               "run of P3 reads a wave table."), "",
        *_remade(p3)]


def _drag_ratios(record: dict[str, Any]) -> str:
    """The text of the ratio of the drag fit at 2 omega_e to the fit at omega_e over the runs of
    P2: its two ends and the runs that give them. A run with a drag fit of 0 has no ratio (no
    division): the text counts it."""
    runs = [(run["drag_2"] / run["drag"], r["chord_froude"], r["k_e"], name)
            for r in record.get("p2", {}).get("points", []) for name, run in r["runs"].items()
            if run["drag"] != 0.0]
    zero = sum(run["drag"] == 0.0 for r in record.get("p2", {}).get("points", [])
               for run in r["runs"].values())
    with_zero = f"; {zero} runs have a drag fit of 0 at omega_e: no value" if zero else ""
    if not runs:
        return f"no value{with_zero}"
    low, high = min(runs), max(runs)
    above = sum(ratio > 1.0 for ratio, *_ in runs)
    return (f"the fit at 2 omega_e is {low[0]:.0f} (Fn_c {low[1]:g}, k_e {low[2]:g}, run "
            f"{low[3]}) to {high[0]:.0f} (Fn_c {high[1]:g}, k_e {high[2]:g}, run {high[3]}) "
            f"times the fit at omega_e; it is the larger fit in {above} of the {len(runs)} "
            f"runs of P2{with_zero}")


def _limits(record: dict[str, Any]) -> list[str]:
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
        *_item("At zero mean incidence the X force of the lattice is mostly of the second order "
               f"in the sea: measured in this record ({_drag_ratios(record)}), no source. The "
               "`drag_error` of the record is against the fit at omega_e: a reported value, not "
               "a miss."),
        "- The phase: the thesis says of Fig. 5.33c \"No explanation is found for the large",
        "  deviation of the phase angle of the lift force for the higher Froude number case\"",
        "  (`walree1999` section 5.3): its own computation differs from the measured phase",
        "  there. No claim of agreement with either.", ""]


def page(record: dict[str, Any]) -> str:
    """The page of the record (made from the record file only)."""
    out = ["# The sea: validation record (stage 6, plan B)", "",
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
    out += _limits(record)
    return "\n".join(out).rstrip() + "\n"


def _wave_table(store: Path, at: str) -> dict[str, Any]:
    """The wave table that the `"wave"` runs of P2 read: the file name in `store` and the key
    that the file holds (`wave_table.stored_key`; None with no file). `at`: "march" or "remake",
    when the key was read."""
    path = store / wave_table.DEFAULT_FILE.name
    return {"file": path.name, "key": wave_table.stored_key(path), "key_read_at": at}


def _retext(value: Any) -> tuple[Any, int]:
    """`value` with each string of `RETEXTED` replaced by the text of today, and the count of
    the strings replaced."""
    if isinstance(value, dict):
        pairs = {k: _retext(v) for k, v in value.items()}
        return {k: v for k, (v, _) in pairs.items()}, sum(n for _, n in pairs.values())
    if isinstance(value, list):
        pairs = [_retext(v) for v in value]
        return [v for v, _ in pairs], sum(n for _, n in pairs)
    if isinstance(value, str) and value in RETEXTED:
        return RETEXTED[value], 1
    return value, 0


KEY_SOURCES = ("src/hydrosandbox/solver/wave_kernel.py", "src/hydrosandbox/solver/wave_table.py")
"""The files of the key of a wave table (`wave_table.key_of`: the kernel source and the grid)."""


def _check_key_source(commit: str) -> None:
    """`--remake` reads the key of the wave table after the run: the files of the key must be
    those of the commit of the run (`git diff` of the tree of today against it), else the key
    of today is not that of the run."""
    found = subprocess.run(["git", "diff", "--quiet", commit, "--", *KEY_SOURCES], cwd=ROOT,
                           check=False)
    if found.returncode != 0:
        raise ValueError(f"the files of the wave table key changed since {commit}: the key of "
                         "the run is not known; run P2 again")


def remake(record: dict[str, Any], store: Path) -> dict[str, Any]:
    """The record made again from its points with no case run (`--remake`): each health text of
    `RETEXTED` gets the text of today, P2 gets `wave_table` (the key read now from `store`,
    `key_read_at` "remake"), P3 gets `wave_table` None, and each part gets `remade`: the
    commit, the date and the tree of this run (`changed`, `new`), the count of the texts
    replaced, and what was done. The values and `version` (the run that made them) do not
    change."""
    run = _version()
    if "p2" in record:
        _check_key_source(record["p2"]["version"]["commit"])
    out: dict[str, Any] = {}
    for part, data in record.items():
        data, count = _retext(data)
        data["wave_table"] = _wave_table(store, "remake") if part == "p2" else None
        data["remade"] = {
            "commit": run["commit"], "date": run["date"], "changed": run["changed"],
            "new": run["new"], "texts_replaced": count,
            "what": (f"No case ran. The values and `version` are those of the run of commit "
                     f"{data['version']['commit']}. {count} health lines got the text of today "
                     "(`RETEXTED`: no value changed)."
                     + (" The key of the wave table was read from the store after the run "
                        "(the files of the key did not change since the run: "
                        "`_check_key_source`)." if part == "p2" else "")),
        }
        out[part] = data
    return out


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
    parser.add_argument("--record", type=Path, default=None)
    parser.add_argument("--probe", nargs=2, default=None, metavar=("FROUDE", "INDEX"))
    parser.add_argument("--page", action="store_true")
    parser.add_argument("--verdict", action="store_true")
    parser.add_argument("--remake", action="store_true")
    args = parser.parse_args(argv)
    if args.remake:
        _write(RECORD, remake(json.loads(RECORD.read_text()), args.store))
        PAGE.write_text(page(json.loads(RECORD.read_text())))
        return 0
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
    if "p2" in args.parts and not table.exists():
        parser.error(f"no full wave table {table}: make it with "
                     "`pixi run python scripts/make_wave_table.py --grid full` (minutes)")
    _check_phase_sign()
    out = RECORD if args.record is None else args.record
    record: dict[str, Any] = json.loads(out.read_text()) if out.exists() else {}
    run = {**_version(), "warp": importlib.metadata.version("warp-lang")}
    makers: dict[str, Callable[[], dict[str, Any]]] = {
        "p2": lambda: p2_walree(args.store, probe),
        "p3": lambda: p3_wake(args.store),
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
            record[part]["wave_table"] = (_wave_table(args.store, "march") if part == "p2"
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
