"""Make the record of the free surface (free-surface design section 8: checks W3 to W5, M1 to M4,
S1, S2, B1 to B3) in `docs/validation/free_surface.json`, and the page
`docs/validation/free_surface.md` from that file.

Run it as one heavy job (house rules: read the free GPU memory first, leave 1 GB):

    nvidia-smi --query-gpu=memory.free --format=csv
    systemd-run --user --scope -q -p MemoryMax=16G -p MemorySwapMax=0 \\
        pixi run python scripts/validate_free_surface.py \\
        --store ~/claude-scratch/2026-12-07/step-time/kept

Options:

- `--parts w5 m1 ...`: run these parts only (default: all of `PARTS`, in that order). The file
  keeps the parts that the run does not make.
- `--store FOLDER`: the store of the kept tables of the MiniPOC and of the kitefoil.
- `--out FILE`: write the record to `FILE` (default `RECORD`), and no page.
- `--coarse`: short runs on the coarse wave table of the tests, to see that the script runs.
  Use it with `--out`; never for the record.
- `--page`: make the page from the record file again (no case runs).

Each part is one function; a part that fails does not stop the others (the exit code is then 1).
The bands are those of the global constraints of the plan (section 8 of the design); a part with
no band is a record. A band that fails stays in the record: no band is changed to pass.

The wave part runs with the table of `wave_table.DEFAULT_FILE` (the full table) unless
`--coarse`. Every case with a free surface gives the incidence with the pitch of the pose
(decision D3) and sets the height so that the reference point of the check is at its depth.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import math
import subprocess
import sys
import time
import traceback
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.validate_lift import _module, _version, _write, run_lines

RECORD = ROOT / "docs" / "validation" / "free_surface.json"
PAGE = ROOT / "docs" / "validation" / "free_surface.md"
DATA = ROOT / "tests" / "validation" / "data"
CRAFTS = ROOT / "tests" / "data" / "crafts"
COARSE_TABLE = ROOT / "tests" / "data" / "wave_table_coarse.npz"
PARTS = ("s1", "w2", "w5", "m1", "w4", "w3", "m2", "m3", "m4", "s2", "b")
G = 9.80665
FPS = 0.3048

W5_BAND = 0.01
"""W5: 1 % on C_Zr (global constraints)."""
M1_BAND = 0.03
"""M1: 3 % for h/c >= 1 (global constraints); a record at 0.59 and 0.84."""
W4_ADD = 1e-3
"""W4: the settled difference of today ("image") plus 1e-3 in lift (global constraints)."""
S1_GATE_MS = 4.0
S1_RULING = ("Kernel joining (design 19.41, 2026-12-10) and fast math V1 in the velocity "
             "kernels (design 19.42, Denis 2026-12-11): S1 passes the 4 ms gate on 'wave + "
             "factors' (the target that the owner ruling of 2026-12-09 'Recover time, keep "
             "results' set for the work after stage 5; the wave part stays as built). S2 is run "
             "again on the one-kernel Bi-CGSTAB solve (kernel joining, A1): its band is not "
             "changed. S2 is run again with fast math V1.")
W5_RULING = ("Stage 5 decisions task 4 (controller ruling; the band and the pitch are not "
             "changed): on the widened table (key df5ad1921a02, b_max 2.54) W5 at Fn_c 1.6 is "
             "inside the table (b 2.13; no clamped read, no P4 clamp) and misses the band: C_Zr "
             "0.8965 against 0.885 (+1.30 %, band 1 %). Not the mesh: 12x32 gives +1.28 %. "
             "Measured sensitivity to the incidence of the pose: at this Fn_c C_Zr grows "
             "linearly with the pitch: +0.46 % at 1.5 deg, +1.30 % at 3, +2.98 % at 6 (record "
             "rows), and in a probe -0.22 % at 0.25 deg, -0.09 % at 0.5, +0.19 % at 1.0 "
             "(about 0.0049 per deg; the line gives 0.882, -0.36 %, at 0 deg). At Fn_c 3.2 and "
             "6.4 the pitch changes C_Zr by 0.24 % and 0.003 % only. The cause of this "
             "sensitivity is not measured (one guess: the depths of the pitched pose about "
             "h = 1 c; another: the wake laid along the pitched pose). walree1999 does not give "
             "the incidence of Table 5.2 and W5_PITCH_DEG (3 deg) has no source. Before: "
             "outside the table, +3.32 % with the P4 clamp (task 12). The owner decides the "
             "incidence of the check.")
M1_RULING = ("Task 12 fix round 1 (controller ruling): M1 AR 4 at 15 fps misses the 3 % band "
             "(1.09 c: 0.8920 against 0.9237, -3.43 %; 2.09 c: 0.9658 against 0.9989, -3.32 %). "
             "The tank no. 2 is 6.0 ft deep: sqrt(g h) = 13.9 fps, so the depth Froude number "
             "is 1.08, near the critical speed (wadlin1955 md lines 112, 578 to 592); the model "
             "is deep water. Not confirmed: wadlin1955 found no appreciable effect of the "
             "critical speed on the lift-curve slope (md lines 104, 240). The 2.09 c point at "
             "15 fps has the same pixel as the 4.09 c point (the symbols merge): it is not an "
             "independent read.")
M1_TANK_DEPTH_FT = 6.0
"""The water depth of Langley tank no. 2 (wadlin1955 md lines 196, 222; Fig. 4)."""
M1_FAILED = {(15.0, 1.09), (15.0, 2.09)}
"""The M1 points (fps, h/c) of the strict expected failure `M1_RULING`."""


# Common


def _hs() -> Any:
    import hydrosandbox as hs

    return hs


def _surface(solve: Any, surface: str, coarse: bool) -> Any:
    """`solve` with the free surface `surface` and, with `coarse`, the coarse wave table."""
    table = str(COARSE_TABLE) if coarse and surface == "wave" else None
    return solve.with_(free_surface=surface, wave_table=table)


def _level(speed: float, pitch: float) -> dict[Any, float]:
    """The body velocities of a level run at `speed` with the pitch `pitch`: the earth velocity
    is horizontal (decision D3)."""
    hs = _hs()
    return {hs.flight.surge: speed * math.cos(pitch), hs.flight.heave: speed * math.sin(pitch)}


def _pose(height: float, pitch: float = 0.0, roll: float = 0.0) -> dict[Any, float]:
    hs = _hs()
    return {hs.flight.height: height, hs.flight.pitch: pitch, hs.flight.roll: roll}


def _lift_drag(force: Any, pitch: float) -> tuple[float, float]:
    """The lift (earth up) and the drag (against the level flight) of the body force `force`
    (3,) at the pitch `pitch` (no roll)."""
    down = (-math.sin(pitch), 0.0, math.cos(pitch))
    ahead = (math.cos(pitch), 0.0, math.sin(pitch))
    return (-sum(f * d for f, d in zip(force[:3], down, strict=True)),
            -sum(f * a for f, a in zip(force[:3], ahead, strict=True)))


def _new_lines(result: Any) -> list[str]:
    """The health texts of the lines of `result` that `validate_lift.run_lines` keeps (ruling
    H19)."""
    from hydrosandbox.health import texts

    return list(texts(run_lines(result.health_lines)))


def _load(name: str) -> Any:
    hs = _hs()
    return hs.load(str(CRAFTS / f"{name}.py"))


def _import(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, CRAFTS / f"{name}.py")
    if spec is None or spec.loader is None:
        raise ImportError(name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _line_fit(xs: Sequence[float], ys: Sequence[float]) -> tuple[float, float]:
    """The least-squares line `y = a (x - x0)`: (a, x0)."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    a = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sum(
        (x - mx) ** 2 for x in xs)
    return a, mx - my / a


# W2: the record of the table check (no case runs)


W2_RECORD = {
    "source": "stage 5 decisions task 3 (commit bb78439, `scripts/make_wave_table.py "
              "--check-random 2000 --seed 0, 1, 2`, the full table key df5ad1921a02, "
              "U_LOW_MS 2.0 m/s, a density 48; logs "
              "~/claude-scratch/2026-12-09/stage5-decisions/task3-w2-a48-seed0.log to seed2.log)",
    "table_key": "df5ad1921a02",
    "band": 1e-3,
    "seeds": [0, 1, 2],
    "table_at_craft_pairs": {"pairs": 2000, "worst": 5.38e-4,
                             "worst_by_seed": [5.38e-4, 5.06e-4, 4.87e-4],
                             "p99_by_seed": [2.89e-4, 2.74e-4, 2.64e-4], "above_band": 0},
    "segment_record": {
        "segments": 1000, "worst": 2.27e-2, "worst_by_seed": [1.25e-2, 2.27e-2, 9.58e-4],
        "above_band_by_seed": [1, 1, 0],
        "worst_at": "seed 1, U 2.05 m/s, ds 27.4 mm, r_c 46.5 mm, dx 0.832 m, depths 3.7 and "
                    "3.9 mm; the table part 2.27e-2, the span rule 3.7e-6",
        "misses": "each a table miss of a shallow pair (both points 1.7 to 4.2 mm deep) at U "
                  "2.02 to 2.05 m/s",
        "stated_limit": "inside SHALLOW_PART: both points 4.2 mm deep or less, so the "
                        "shallow-part line fires for any part with a mean chord of more than "
                        "16.8 mm at that depth (the smallest mean chord of a project foil is "
                        "50.75 mm, the MiniPOC elevators)"},
    "near_track_corner": {
        "pairs": 1000, "above_band": 4, "above_band_by_seed": [2, 4, 4], "worst": 1.39e-2,
        "worst_by_seed": [4.71e-3, 5.62e-3, 1.39e-2],
        "worst_at": "seed 2 (the log gives the range of the misses only)",
        "misses": "|dy|/dx 0.043 or less, the deeper point 6.6 mm deep or less, U 1.64 to "
                  "3.12 m/s",
        "stated_limit": "inside SHALLOW_PART: both points 6.6 mm deep or less, so the "
                        "shallow-part line fires for any part with a mean chord of more than "
                        "26.4 mm at that depth (the smallest mean chord of a project foil is "
                        "50.75 mm, the MiniPOC elevators); controller ruling of task 9, kept "
                        "in stage 5 decisions task 3"},
}
"""W2 of the design (the table against the direct kernel), measured on the full table of the
stage 5 decisions (task 3)."""


def w2_record() -> dict[str, Any]:
    """W2: no case runs; the values of `W2_RECORD`."""
    return {**W2_RECORD, "pass": W2_RECORD["table_at_craft_pairs"]["worst"] <= W2_RECORD["band"]}


# The lone wing of W3, W4 (part 2) and W5: walree1999 Table 5.2


WING_CHORD_M, WING_SPAN_M = 0.1, 0.6
"""Rectangular, aspect ratio 6, uncambered (NACA 0012: the lattice is on the mean line)."""
W5_MESH = (8, 16)
"""(chordwise, strips): `walree1999` section 5.1 (corpus md line 3876): N = 8, M = 16 for errors
below 1 % against analytic and test data. Fixed before the run."""
W5_MESH_CHECK = (12, 32)
W5_PITCH_DEG = 3.0
"""The incidence of W5. No source (`walree1999` does not give the incidence of Table 5.2; the
linear ratio does not read it): the pitch of the settle test of task 10. The record also gives
1.5 and 6 deg. Cost if wrong: the part of C_Zr that is not linear in the incidence."""
W5_DEPTH_C = 1.0
"""h = 1 chord (Table 5.2), taken at the quarter-chord point (the body origin). No source for
the reference point; cost: a depth error of up to 0.25 c sin(pitch), 1.3 mm at 3 deg."""


def _wing_sim(surface: str, speed: float, coarse: bool, mesh: tuple[int, int] = W5_MESH,
              engine: str = "reference", min_speed: float | None = None) -> tuple[Any, Any]:
    """The lone wing of W5 (quarter-chord point at the body origin) built with `surface`;
    `min_speed`: `Solve.wave_min_speed_ms` (None: the default of the build, plan ruling P4)."""
    hs = _hs()
    section = hs.Airfoil.naca4("0012")
    x_le = 0.25 * WING_CHORD_M
    wing = hs.Foil("wing", sections=tuple(
        hs.Section((x_le, y, 0.0), WING_CHORD_M, section)
        for y in (-0.5 * WING_SPAN_M, 0.5 * WING_SPAN_M)))
    craft = hs.Craft("w5_wing", axes=hs.Axes.BODY, parts=[wing],
                     body=hs.Body(10.0, cg_m=(0.0, 0.0, 0.0), gyradius_m=(0.3, 0.1, 0.3)))
    chordwise, strips = mesh
    solve = hs.Solve(dt_s=WING_CHORD_M / (chordwise * speed), reference_speed_ms=speed,
                     speed_range_ms=(0.95 * speed, 1.05 * speed),
                     parts={"wing": hs.PartMesh(chordwise, least_strips=strips)},
                     density_kgm3=1000.0, viscosity_m2s=1.0e-6, lift="lattice", engine=engine)
    solve = _surface(solve, surface, coarse).with_(wave_min_speed_ms=min_speed)
    return craft, hs.build(craft, hs.mesh(craft, solve), solve)


def _chord_speed(froude: float) -> float:
    return froude * math.sqrt(G * WING_CHORD_M)


def w5_walree(coarse: bool) -> dict[str, Any]:
    """W5: `walree1999` Table 5.2 (corpus md lines 3900 to 3913): the ratio of the steady force
    coefficients with and without the wave terms G^f (eq. 5.5) of a rectangular uncambered wing
    of aspect ratio 6 at h = 1 c. The design takes "wave" over "image" (the image is the limit of
    G^f -> 0). Band `W5_BAND` on C_Zr at the mesh `W5_MESH` and `W5_PITCH_DEG`; C_Xr (X = the
    force along the flight) is a record. Also the mesh `W5_MESH_CHECK` and the pitches 1.5 and
    6 deg (records). The health lines of each case: a clamped line means a read out of the range
    of the wave table. A speed below the low speed of k0 of the build (plan ruling P4: k0 then
    uses that speed) is banded as it runs; the record adds the case with the low speed set to
    the speed of the case (a record row)."""
    data = json.loads((DATA / "walree1999_table52.json").read_text())
    froudes = data["chord_froude"][:1] if coarse else data["chord_froude"]
    height = -W5_DEPTH_C * WING_CHORD_M
    from hydrosandbox.solver.reference.waves import WAVE_LOW_SPEED_KIND

    rows = []
    for k, froude in enumerate(froudes):
        speed = _chord_speed(froude)
        clamped = False
        meshes = [W5_MESH] if coarse else [W5_MESH, W5_MESH_CHECK]
        pitches = [W5_PITCH_DEG] if coarse else [W5_PITCH_DEG, 1.5, 6.0]
        for mesh in meshes:
            sims = {s: _wing_sim(s, speed, coarse, mesh) for s in ("image", "wave")}
            for pitch_deg in pitches:
                if mesh != W5_MESH and pitch_deg != W5_PITCH_DEG:
                    continue
                pitch = math.radians(pitch_deg)
                found: dict[str, Any] = {}
                for surface, (_, sim) in sims.items():
                    result = sim.captive(_hs().Captive(_level(speed, pitch),
                                                       pose=_pose(height, pitch)))
                    lift, drag = _lift_drag(result.total_wrench_body, pitch)
                    found[surface] = {"lift_n": lift, "x_n": -drag,
                                      "health": _new_lines(result)}
                    # The low speed of k0 (plan ruling P4) acted in a "wave" case: read by kind.
                    clamped |= surface == "wave" and any(
                        line.kind == WAVE_LOW_SPEED_KIND for line in result.health_lines)
                c_zr = found["wave"]["lift_n"] / found["image"]["lift_n"]
                c_xr = found["wave"]["x_n"] / found["image"]["x_n"]
                row = {"chord_froude": froude, "speed_ms": speed, "mesh": list(mesh),
                       "pitch_deg": pitch_deg, "c_zr": c_zr, "c_xr": c_xr,
                       "walree_c_zr": data["c_zr"][k], "walree_c_xr": data["c_xr"][k],
                       "c_zr_error": c_zr / data["c_zr"][k] - 1.0, "cases": found,
                       "banded": mesh == W5_MESH and pitch_deg == W5_PITCH_DEG}
                rows.append(row)
                print(f"w5: Fn {froude} mesh {mesh} pitch {pitch_deg}: C_Zr {c_zr:.4f} "
                      f"(walree {data['c_zr'][k]}), C_Xr {c_xr:.4f}", flush=True)
        if clamped:
            # Record: the same case with the low speed of k0 at the speed of the case (no clamp
            # of k0; the reads outside the table are read at its end, with their line).
            pitch = math.radians(W5_PITCH_DEG)
            found = {}
            for surface in ("image", "wave"):
                _, sim = _wing_sim(surface, speed, coarse, W5_MESH, min_speed=0.99 * speed)
                result = sim.captive(_hs().Captive(_level(speed, pitch), pose=_pose(height, pitch)))
                lift, drag = _lift_drag(result.total_wrench_body, pitch)
                found[surface] = {"lift_n": lift, "x_n": -drag, "health": _new_lines(result)}
            c_zr = found["wave"]["lift_n"] / found["image"]["lift_n"]
            rows.append({"chord_froude": froude, "speed_ms": speed, "mesh": list(W5_MESH),
                         "pitch_deg": W5_PITCH_DEG, "c_zr": c_zr,
                         "c_xr": found["wave"]["x_n"] / found["image"]["x_n"],
                         "walree_c_zr": data["c_zr"][k], "walree_c_xr": data["c_xr"][k],
                         "c_zr_error": c_zr / data["c_zr"][k] - 1.0, "cases": found,
                         "banded": False, "wave_min_speed_ms": 0.99 * speed})
            print(f"w5: Fn {froude} with no clamp of k0: C_Zr {c_zr:.4f}", flush=True)
    banded = [r for r in rows if r["banded"]]
    worst = max(abs(r["c_zr_error"]) for r in banded)
    span = _w5_table_range(coarse)
    for r in rows:
        r["b_at_case_speed"] = span["dy_max_over_c"] / r["chord_froude"] ** 2
        r["outside_table_range"] = r["b_at_case_speed"] > span["b_max"]
    return {"rows": rows, "band": W5_BAND, "worst_c_zr_error": worst,
            "pass": worst <= W5_BAND, "mesh": list(W5_MESH), "pitch_deg": W5_PITCH_DEG,
            "depth_c": W5_DEPTH_C, "source": data.get("source"), "table_range": span,
            "crafts": _craft_froudes()}


POC_EXTENTS = (6.5518, 7.7763, 2.6742)
"""The POC (the full craft of 2026-12-21): largest |dx|, |dy| and the deepest point in m (the
module docstring of `solver.wave_table`, measured with `_extents` of
`tests/solver/test_wave_table.py`; the POC is not in `CRAFT_EXTENTS`)."""


def _w5_table_range(coarse: bool) -> dict[str, Any]:
    """The b range of the wave table against the W5 wing (scale-free). `b = k0 dy`, k0 = g /
    U^2, U = Fn_c sqrt(g c): so `b = (dy / c) / Fn_c^2` at any chord. dy: the largest spanwise
    distance between two strip points of the wing at `W5_MESH` (the pairs of the wave part are
    those of the bound segment middles and the collocation points, at the strip points). The
    wing is inside the b axis only from `Fn_c = sqrt((dy / c) / b_max)`."""
    from hydrosandbox.solver import wave_table

    _, sim = _wing_sim("none", _chord_speed(3.2), coarse)
    y = sim.layout.strip_point[:, 1]
    dy_c = float(y.max() - y.min()) / WING_CHORD_M
    b_max = float(wave_table.FULL_GRID.b_max)
    return {"dy_max_over_c": dy_c, "b_max": b_max,
            "fn_c_lowest_inside": math.sqrt(dy_c / b_max),
            "note": "b = (dy/c) / Fn_c^2: the same at any model scale (scale-free)"}


def _craft_froudes() -> dict[str, Any]:
    """The chord Froude number Fn_c = U_P4 / sqrt(g c) of each foil of the project crafts at
    the P4 speed of the craft (`wave_table.min_speed_ms` on `FULL_GRID` with the extents of the
    craft; plan ruling P4). c: the mean chord of the foil (the strip chords weighted with the
    strip widths, as `reference.cut` rule 8). The POC mesh is made with the step-ratio gate
    open (geometry only: the gate reads the step, not the chords)."""
    hs = _hs()
    from hydrosandbox.solver import wave_table
    from hydrosandbox.solver.layout import layout

    extents = {**wave_table.CRAFT_EXTENTS, "poc": POC_EXTENTS}
    found: dict[str, Any] = {}
    for name, (dx, dy, depth) in extents.items():
        loaded = hs.load(str(ROOT / "vessels" / name / f"{name}.py"), params={})
        craft, solve = loaded.craft, loaded.solve.with_(step_ratio_limits=(1e-3, 1e3))
        lay = layout(craft, hs.mesh(craft, solve))
        p4 = wave_table.min_speed_ms(wave_table.FULL_GRID, dx, dy, 2.0 * depth)
        foils = {}
        for part in craft.lifting_parts():
            if not isinstance(part, hs.Foil):
                continue
            sel = lay.strip_part == lay.part_names.index(part.name)
            width = lay.strip_width_m[sel]
            chord = float((lay.strip_chord_m[sel] * width).sum() / width.sum())
            foils[part.name] = {"mean_chord_m": chord,
                                "fn_c_at_p4": p4 / math.sqrt(G * chord)}
        found[name] = {"p4_speed_ms": p4, "speed_range_ms": list(solve.speed_range_ms),
                       "foils": foils,
                       "lowest_fn_c": min(f["fn_c_at_p4"] for f in foils.values())}
    return found


# M1: wadlin1955 Fig. 15


M1_ALPHA_DEG = (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0)
"""The incidences of the slope fit: the window of C10 inside the test range -3.5 to 4.0 deg of
the AR 4 foil (wadlin1955 md line 226). No source for the window (as C10)."""
M1_AR4_SPEEDS_FPS = (15.0, 20.0, 25.0, 30.0, 35.0)
M1_AR10_SPEEDS_FPS = (15.0, 17.0, 20.0, 22.0, 25.0, 30.0, 35.0, 40.0)


def _slope(sim: Any, speed: float, depth: float, z_c: float, lines: list[str]) -> float:
    """The lift slope (per deg) of a foil whose quarter-chord point is `z_c` below the body
    origin, at the depth `depth` of that point, from the line fit over `M1_ALPHA_DEG`."""
    hs = _hs()
    lifts = []
    for alpha in M1_ALPHA_DEG:
        pitch = math.radians(alpha)
        height = z_c * math.cos(pitch) - depth
        result = sim.captive(hs.Captive(_level(speed, pitch), pose=_pose(height, pitch)))
        lifts.append(_lift_drag(result.total_wrench_body, pitch)[0])
        lines += [line for line in _new_lines(result) if line not in lines]
    return _line_fit(M1_ALPHA_DEG, lifts)[0]


def _foil_sim(name: str, speed: float, coarse: bool) -> tuple[Any, Any, float]:
    """The craft file `name` built at `speed` with "wave" and the lattice lift: (sim, craft,
    chord)."""
    hs = _hs()
    loaded = _load(name)
    craft, solve = loaded.craft, loaded.solve
    foil = craft.lifting_parts()[0]
    chord = float(foil.sections[0].chord_m)
    rings = solve.part(craft, foil.name).chordwise
    setting = _surface(solve.with_(
        dt_s=chord / (rings * speed), reference_speed_ms=speed,
        speed_range_ms=(0.95 * speed, 1.05 * speed), lift="lattice", tables=None,
        engine="reference"), "wave", coarse)
    return hs.build(craft, hs.mesh(craft, setting), setting), craft, chord


def m1_wadlin(coarse: bool) -> dict[str, Any]:
    """M1: `wadlin1955` Fig. 15. AR 4 (craft file `wadlin_ar4.py`, tank no. 2): the lift slope
    at each depth over the slope at 4.09 chords at the same speed, against the digitised points
    of Fig. 15(e) (`wadlin1955_ar4.json`). Band `M1_BAND` at the depths of 1 chord and more
    (1.09, 2.09, 3.09); a record at 0.59. Also the ratio to 3.09 (godo2023 section 3.2.1 takes
    3.09 as infinite depth). AR 10 (craft file `wadlin_ar10.py`): the slope at 0.84 chords over
    the slope at 3.84 chords against (0.84 point) / (3.84 point) of Fig. 15(a) and (b) at the
    same speed: a record. The lattice lift on the reference engine with "wave" (the slope
    ratio takes out the section factor of the lift to first order: no source; cost: the
    change of the spanwise loading with depth in the section factor, small)."""
    ar4 = json.loads((DATA / "wadlin1955_ar4.json").read_text())
    ar10 = json.loads((DATA / "wadlin1955_ar10.json").read_text())["fig_15"]
    speeds = M1_AR4_SPEEDS_FPS[2:3] if coarse else M1_AR4_SPEEDS_FPS
    depths = (0.59, 1.09, 4.09) if coarse else tuple(ar4["depths_c"])
    found: dict[str, Any] = {"ar4": [], "ar10": []}
    for fps in speeds:
        speed = fps * FPS
        sim, _, chord = _foil_sim("wadlin_ar4", speed, coarse)
        lines: list[str] = []
        slopes = {d: _slope(sim, speed, d * chord, 0.0, lines) for d in depths}
        for d in depths:
            measured = next((p for p in ar4["points"][f"{d:g}"] if p["speed_fps"] == fps), None)
            ratio = slopes[d] / slopes[4.09]
            row = {"speed_fps": fps, "depth_c": d, "slope_per_deg": slopes[d],
                   "ratio_to_4_09": ratio,
                   "ratio_to_3_09": slopes[d] / slopes[3.09] if 3.09 in slopes else None,
                   "measured": None if measured is None else measured["a2_over_a1"],
                   "how": None if measured is None else measured["how"],
                   "banded": d >= 1.0 and d != 4.09, "health": lines}
            if measured is not None:
                row["error"] = ratio / measured["a2_over_a1"] - 1.0
            found["ar4"].append(row)
        print(f"m1: AR 4 {fps:g} fps " + ", ".join(
            f"{d:g}: {slopes[d] / slopes[4.09]:.4f}" for d in depths), flush=True)
    speeds10 = M1_AR10_SPEEDS_FPS[2:3] if coarse else M1_AR10_SPEEDS_FPS
    for fps in speeds10:
        speed = fps * FPS
        sim, craft, chord = _foil_sim("wadlin_ar10", speed, coarse)
        z_c = float(craft.lifting_parts()[0].sections[0].le_m[2])
        lines = []
        deep = _slope(sim, speed, 3.84 * chord, z_c, lines)
        shallow = _slope(sim, speed, 0.84 * chord, z_c, lines)
        row: dict[str, Any] = {"speed_fps": fps, "ratio": shallow / deep, "health": lines}
        for tank in ("tank_1", "tank_2"):
            pts = ar10[tank]["points"]
            a = next((p for p in pts["0.84"] if p["speed_fps"] == fps), None)
            b = next((p for p in pts["3.84"] if p["speed_fps"] == fps), None)
            if a is not None and b is not None:
                row[tank] = a["a2_over_a1"] / b["a2_over_a1"]
        found["ar10"].append(row)
        print(f"m1: AR 10 {fps:g} fps 0.84/3.84 {shallow / deep:.4f}", flush=True)
    banded = [r for r in found["ar4"] if r["banded"] and "error" in r]
    worst = max((abs(r["error"]) for r in banded), default=0.0)
    found.update({"band": M1_BAND, "worst_error": worst, "pass": worst <= M1_BAND,
                  "alpha_deg": list(M1_ALPHA_DEG),
                  "mean_error_by_depth": {
                      f"{d:g}": sum(r["error"] for r in found["ar4"] if r["depth_c"] == d
                                    and "error" in r)
                      / max(1, sum(1 for r in found["ar4"] if r["depth_c"] == d and "error" in r))
                      for d in depths}})
    return found


# W4: the march against the steady solve at a trim (part 1), the fast heave (part 2)


def _minipoc(store: Path, surface: str, coarse: bool, engine: str = "warp",
             lift: str | None = None, on_disk: Sequence[str] | None = None,
             tables: Path | None = None) -> tuple[Any, Any, Any, dict[Any, Any], Any]:
    """The MiniPOC craft file built with `surface` on `engine`: (sim, craft, solve, ties,
    trim problem). `store`: the folder of the store of the build, with the kinds `on_disk` on
    disk (None: the default kinds of `Store`, each kept result). `tables`: the folder of the
    full wave table of a `"wave"` build (`wave_table.DEFAULT_FILE.name` in it); None: the table
    of `_surface`. A coarse build with `tables` is a fault of the caller (`ValueError`)."""
    hs = _hs()
    from hydrosandbox.solver import wave_table
    from hydrosandbox.store import Store

    if coarse and tables is not None:
        raise ValueError("_minipoc: a coarse build reads the coarse table, not `tables`")
    loaded = hs.load(str(ROOT / "vessels" / "minipoc" / "minipoc.py"), params={})
    craft, solve = loaded.craft, loaded.solve
    if lift is not None:
        solve = solve.with_(lift=lift)
    solve = _surface(solve.with_(engine=engine), surface, coarse)
    if tables is not None and surface == "wave":
        solve = solve.with_(wave_table=str(tables / wave_table.DEFAULT_FILE.name))
    sim = hs.build(craft, hs.mesh(craft, solve), solve, store=Store(store, on_disk=on_disk))
    ties = {
        craft.thing("flap_stbd", hs.Flap).command: craft.thing("flap_port", hs.Flap).command,
        craft.thing("yaw_stbd", hs.Joint).command: craft.thing("yaw_port", hs.Joint).command,
        craft.thing("rake_stbd", hs.Joint).command: craft.thing("rake_port", hs.Joint).command,
        craft.part("prop_stbd", hs.Propeller).command:
            craft.part("prop_port", hs.Propeller).command,
    }
    return sim, craft, solve, ties, sim.trim_problem(motion=hs.STRAIGHT, ties=ties)


MINIPOC_HEIGHT_M = 0.15
"""The ride height of the MiniPOC checks: that of S1 (task 11)."""


def _minipoc_trim(problem: Any, craft: Any, speed: float, surface: str) -> Any:
    return problem.solve(_b2_pins(craft, speed, surface))


def _trim_motion(trim: Any) -> dict[Any, float]:
    hs = _hs()
    keys = (hs.flight.surge, hs.flight.sway, hs.flight.heave, hs.flight.roll_rate,
            hs.flight.pitch_rate, hs.flight.yaw_rate)
    return {k: float(v) for k, v in zip(keys, trim.nu, strict=True)}


def _foils(craft: Any) -> list[Any]:
    hs = _hs()
    return [p for p in craft.lifting_parts() if isinstance(p, hs.Foil)]


def w4_part_1(store: Path, coarse: bool) -> dict[str, Any]:
    """W4 part 1: the MiniPOC trimmed with "wave" at 6 m/s and the ride height
    `MINIPOC_HEIGHT_M` (GPU engine), then on the reference engine at the motion, the angles and
    the pose of that trim: the captive (steady) solve and a held march (`Prescribed`, default
    wake of the craft file) with "wave" and with "image". The lift (earth up) of the foils at the
    last step of the march against the steady lift. Band: the "image" difference (today) plus
    `W4_ADD`."""
    hs = _hs()
    _, craft, _, _, problem = _minipoc(store, "wave", coarse)
    trim = _minipoc_trim(problem, craft, 6.0, "wave")
    pitch = float(trim[hs.flight.pitch])
    pose = _pose(MINIPOC_HEIGHT_M, pitch)
    motion = _trim_motion(trim)
    angles = dict(trim.angles)
    found: dict[str, Any] = {"trim": {"pitch_deg": math.degrees(pitch),
                                      "height_m": MINIPOC_HEIGHT_M, "speed_ms": 6.0,
                                      "health": list(trim.health)}}
    for surface in ("image", "wave"):
        sim, craft_r, solve, _, _ = _minipoc(store, surface, coarse, engine="reference")
        foils = _foils(craft_r)
        steady = sim.captive(hs.Captive(motion, angles, pose=pose))
        steady_lift = sum(_lift_drag(steady.wrench(f).force_n, pitch)[0] for f in foils)
        span = 2.0 * float(abs(sim.layout.strip_point[:, 1]).max())
        steps = 60 if coarse else int(2.0 * (2.0 * span) / (6.0 * solve.dt_s)) + 100
        march = sim.prescribed(hs.Prescribed(motion, angles, duration_s=(steps - 1) * solve.dt_s,
                                             pose=pose))
        lift = [sum(_lift_drag(march.wrench(f).force_n[k], pitch)[0] for f in foils)
                for k in range(steps)]
        tail = max(abs(lift[k] - lift[k - 1]) for k in range(steps - 50, steps)) / abs(steady_lift)
        found[surface] = {"steady_lift_n": steady_lift, "march_lift_n": lift[-1], "steps": steps,
                          "dt_s": solve.dt_s, "difference": abs(lift[-1] - steady_lift)
                          / abs(steady_lift), "tail": tail,
                          "health": _new_lines(march)[:20]}
        print(f"w4: {surface} steady {steady_lift:.2f} march {lift[-1]:.2f} "
              f"difference {found[surface]['difference']:.3e} tail {tail:.1e}", flush=True)
    band = found["image"]["difference"] + W4_ADD
    found.update({"band": band, "pass": found["wave"]["difference"] <= band})
    return found


W4_HEAVE = {"depth_c": 1.0, "amplitude_c": 0.75, "reduced_frequency": 0.25, "speed_ms": 6.0,
            "pitch_deg": 3.0, "periods": 4, "mesh": (4, 16)}
"""W4 part 2: walree1999 section 5.2 (the heave of amplitude 0.75 c about h = 1 c at k = 0.25,
k = omega c / (2 U)). The speed, the pitch and the mesh: no source (the W5 wing at the speed of
the settle test of task 10)."""


@contextmanager
def _wave_in_step() -> Iterator[list[int]]:
    """The wave part solved again inside each step of the reference engine (in place of one step
    of lag): after the solve with the lagged wave velocity, iterate gamma_{k+1} = solve(inverse,
    right + n . w(gamma_lag) - n . w(gamma_k)) to a change below 1e-12 of the largest gamma (50
    iterations at most). The wraps read `reference.step.wave_velocity` and `solve`; the dry rows
    stay 0. Yields the count of iterations of each step."""
    import importlib

    import numpy as np

    module = importlib.import_module("hydrosandbox.solver.reference.step")

    original_wave, original_solve = module.wave_velocity, module.solve
    pending: dict[str, Any] = {}
    counts: list[int] = []

    def wave(*args: Any, **kwargs: Any) -> Any:
        out = original_wave(*args, **kwargs)
        if kwargs.get("receive") is args[1].ring_receiver:
            pending["call"], pending["lagged"] = (args, kwargs), out[0]
        return out

    def solve(inverse: Any, right: Any) -> Any:
        gamma = original_solve(inverse, right)
        if "call" not in pending:
            return gamma
        (args, kwargs), lagged = pending.pop("call"), pending.pop("lagged")
        caller = sys._getframe(1).f_locals
        normals, dry = caller["step_geometry"].normals, caller["dry"]
        base = right + np.sum(lagged * normals, axis=1)
        count = 0
        for count in range(1, 51):
            now, _ = original_wave(args[0], args[1], gamma, *args[3:], **kwargs)
            moved = base - np.sum(now * normals, axis=1)
            if dry is not None:
                moved[dry] = 0.0
            new = original_solve(inverse, moved)
            change = float(np.max(np.abs(new - gamma)))
            gamma = new
            if change <= 1e-12 * float(np.max(np.abs(gamma))):
                break
        counts.append(count)
        return gamma

    setattr(module, "wave_velocity", wave)  # noqa: B010 - a wrap of the module function
    setattr(module, "solve", solve)  # noqa: B010
    try:
        yield counts
    finally:
        setattr(module, "wave_velocity", original_wave)  # noqa: B010
        setattr(module, "solve", original_solve)  # noqa: B010


def w4_part_2(coarse: bool) -> dict[str, Any]:
    """W4 part 2 (record): the lone wing of W5 in the heave of `W4_HEAVE` with "wave": the march
    of the engine (one step of lag of the wave part) against the same march with the wave part
    solved again inside the step (`_wave_in_step`). The lift over the last two periods: the
    largest difference over the lift range, and the first harmonic (amplitude, phase) of each."""
    import numpy as np

    hs = _hs()
    from hydrosandbox.case.laws import Sine

    p = W4_HEAVE
    speed, pitch = p["speed_ms"], math.radians(p["pitch_deg"])
    omega = 2.0 * p["reduced_frequency"] * speed / WING_CHORD_M
    amplitude = p["amplitude_c"] * WING_CHORD_M
    _, sim = _wing_sim("wave", speed, coarse, tuple(p["mesh"]))
    dt = WING_CHORD_M / (p["mesh"][0] * speed)
    periods = 2 if coarse else p["periods"]
    steps = round(periods * 2.0 * math.pi / omega / dt) + 1
    # The earth velocity (U, 0, w_e(t)) in body axes at the pitch: surge U cos - w_e sin,
    # heave U sin + w_e cos; w_e(t) = A omega cos(omega t), so the depth is h + A sin(omega t).
    motion = {hs.flight.surge: Sine(speed * math.cos(pitch), -math.sin(pitch) * amplitude * omega,
                                    omega / (2.0 * math.pi), math.pi / 2.0),
              hs.flight.heave: Sine(speed * math.sin(pitch), math.cos(pitch) * amplitude * omega,
                                    omega / (2.0 * math.pi), math.pi / 2.0)}
    case = hs.Prescribed(motion, duration_s=(steps - 1) * dt,
                         pose=_pose(-p["depth_c"] * WING_CHORD_M, pitch))
    lag = sim.prescribed(case)
    with _wave_in_step() as counts:
        again = sim.prescribed(case)
    found: dict[str, Any] = {"case": {**p, "mesh": list(p["mesh"]), "omega_rad_s": omega,
                                      "dt_s": dt, "steps": steps}}
    window = round(2.0 * 2.0 * math.pi / omega / dt) if not coarse else steps // 2
    series = {}
    for name, result in (("lag", lag), ("in_step", again)):
        lift = np.array([_lift_drag(f, pitch)[0] for f in result.total_wrench_body])
        t = np.asarray(result.time_s)
        tail, tt = lift[-window:], t[-window:]
        basis = np.stack([np.ones_like(tt), np.cos(omega * tt), np.sin(omega * tt)], axis=1)
        c, *_ = np.linalg.lstsq(basis, tail, rcond=None)
        series[name] = tail
        found[name] = {"mean_n": float(c[0]), "amplitude_n": float(math.hypot(c[1], c[2])),
                       "phase_deg": math.degrees(math.atan2(-c[2], c[1])),
                       "health": _new_lines(result)[:10]}
    span = float(np.max(series["in_step"]) - np.min(series["in_step"]))
    found["largest_difference_over_range"] = float(
        np.max(np.abs(series["lag"] - series["in_step"]))) / span
    found["phase_lag_deg"] = found["lag"]["phase_deg"] - found["in_step"]["phase_deg"]
    found["amplitude_ratio"] = found["lag"]["amplitude_n"] / found["in_step"]["amplitude_n"]
    found["iterations"] = {"largest": max(counts, default=0),
                           "mean": sum(counts) / max(1, len(counts))}
    print(f"w4 part 2: difference {found['largest_difference_over_range']:.3e}, phase "
          f"{found['phase_lag_deg']:.3f} deg, iterations {found['iterations']}", flush=True)
    return found


def w4_march(store: Path, coarse: bool) -> dict[str, Any]:
    return {"part_1": w4_part_1(store, coarse), "part_2": w4_part_2(coarse)}


# W3: the wave drag by Kutta-Joukowski against wu1953


@contextmanager
def _kj_wave() -> Iterator[list[dict[str, Any]]]:
    """Each load of a captive solve with a wave velocity: the loads again with no wave velocity
    at the same gamma (`simulator.loads`), and with no wave velocity and no pose (so no image).
    Yields (layout, gamma, the wrench of the wave velocity, the wrench of the image)."""
    import inspect

    from hydrosandbox.sim import simulator

    original = simulator.loads
    signature = inspect.signature(original)
    found: list[dict[str, Any]] = []

    def wrapped(*args: Any, **kwargs: Any) -> Any:
        out = original(*args, **kwargs)
        if kwargs.get("wave_velocity") is not None:
            bare = original(*args, **{**kwargs, "wave_velocity": None})
            free = original(*args, **{**kwargs, "wave_velocity": None, "pose": None})
            bound = signature.bind(*args, **kwargs).arguments
            found.append({"layout": bound["layout"], "gamma": bound["gamma"],
                          "wrench": out.total_wrench - bare.total_wrench,
                          "image_wrench": bare.total_wrench - free.total_wrench})
        return out

    simulator.loads = wrapped
    try:
        yield found
    finally:
        simulator.loads = original


def _fourier(y0: Any, y1: Any, gamma: Any, mu: Any) -> tuple[Any, Any]:
    """wu1953 eq. (27) for a circulation that is constant on each strip [y0, y1]:
    f = (1/pi) sum G (sin mu y1 - sin mu y0) / mu, g = (1/pi) sum G (cos mu y0 - cos mu y1) / mu."""
    import numpy as np

    mu = np.asarray(mu, dtype=float)[:, None]
    safe = np.where(mu == 0.0, 1.0, mu)
    f = (gamma * (np.sin(safe * y1) - np.sin(safe * y0)) / safe).sum(axis=1) / math.pi
    g = (gamma * (np.cos(safe * y0) - np.cos(safe * y1)) / safe).sum(axis=1) / math.pi
    f = np.where(mu[:, 0] == 0.0, (gamma * (y1 - y0)).sum() / math.pi, f)
    g = np.where(mu[:, 0] == 0.0, 0.0, g)
    return f, g


def _trapezoid(y: Any, x: Any) -> float:
    import numpy as np

    return float(np.sum(0.5 * (y[1:] + y[:-1]) * np.diff(x)))


def _wu_d4(y0: Any, y1: Any, gamma: Any, h: float, kappa: float, rho: float,
           n: int = 200001) -> float:
    """wu1953 eq. (29) with t = tan(theta): sec^5 dtheta = (1 + t^2)^(3/2) dt, the argument
    kappa sec^2 sin = kappa t sqrt(1 + t^2); t to the point where the exponent is -40."""
    import numpy as np

    top = math.sqrt(max(1.0, 40.0 / (2.0 * h * kappa) - 1.0))
    t = np.linspace(0.0, top, n)
    s = 1.0 + t * t
    f, g = _fourier(y0, y1, gamma, kappa * t * np.sqrt(s))
    return math.pi * rho * kappa**2 * _trapezoid(np.exp(-2.0 * h * kappa * s) * (f * f + g * g)
                                                 * s**1.5, t)


def _wu_d23(y0: Any, y1: Any, gamma: Any, h: float, rho: float, n: int = 200001) -> float:
    """wu1953 eq. (28): D2 + D3 = -(pi rho / 4) int exp(-2 h mu) (f^2 + g^2) mu dmu."""
    import numpy as np

    mu = np.linspace(0.0, 40.0 / (2.0 * h), n)
    f, g = _fourier(y0, y1, gamma, mu)
    return -math.pi * rho / 4.0 * _trapezoid(np.exp(-2.0 * h * mu) * (f * f + g * g) * mu, mu)


def _bessel_j1(x: Any) -> Any:
    """J1(x) = (1/pi) int_0^pi cos(tau - x sin tau) dtau (trapezoid, 4001 points)."""
    import numpy as np

    tau = np.linspace(0.0, math.pi, 4001)
    values = np.cos(tau[None, :] - np.asarray(x)[:, None] * np.sin(tau[None, :]))
    return (values[:, 1:] + values[:, :-1]).sum(axis=1) * 0.5 * (tau[1] - tau[0]) / math.pi


def _wu_self_test() -> dict[str, Any]:
    """The elliptic loading Gamma0 sqrt(1 - (y/a)^2) on 400 strips: `_wu_d4` against wu1953
    eq. (63) (f = Gamma0 J1(mu a) / mu); and the limit kappa -> 0 of `_wu_d4` against
    -2 (D2 + D3) (the substitution mu = kappa sec^2 near theta = pi/2)."""
    import numpy as np

    a, h, kappa, rho = 0.3, 0.1, 1.0, 1000.0
    edges = np.linspace(-a, a, 401)
    middle = 0.5 * (edges[1:] + edges[:-1])
    gamma = np.sqrt(1.0 - (middle / a) ** 2)
    strips = _wu_d4(edges[:-1], edges[1:], gamma, h, kappa, rho, n=20001)
    top = math.sqrt(40.0 / (2.0 * h * kappa) - 1.0)
    t = np.linspace(0.0, top, 20001)
    s = 1.0 + t * t
    mu = kappa * t * np.sqrt(s)
    safe = np.where(mu == 0.0, 1.0, mu)
    f = np.where(mu == 0.0, a / 2.0, _bessel_j1(safe * a) / safe)
    closed = math.pi * rho * kappa**2 * _trapezoid(np.exp(-2.0 * h * kappa * s) * f * f * s**1.5, t)
    small = 1e-3
    limit = _wu_d4(edges[:-1], edges[1:], gamma, h, small, rho, n=400001)
    d23 = _wu_d23(edges[:-1], edges[1:], gamma, h, rho)
    return {"elliptic_strips": strips, "elliptic_eq_63": closed,
            "elliptic_ratio": strips / closed, "kappa_small": small,
            "d4_at_small_kappa": limit, "minus_2_d23": -2.0 * d23,
            "limit_ratio": limit / (-2.0 * d23)}


def _w3_row(froude: float, coarse: bool, min_speed: float | None) -> dict[str, Any]:
    """One row of W3 at the chord Froude number `froude` (`min_speed`: `_wing_sim`)."""
    import numpy as np

    from hydrosandbox.sim.simulator import wave_setup

    speed = _chord_speed(froude)
    pitch = math.radians(W5_PITCH_DEG)
    height = -W5_DEPTH_C * WING_CHORD_M
    _, sim = _wing_sim("wave", speed, coarse, min_speed=min_speed)
    with _kj_wave() as found:
        result = sim.captive(_hs().Captive(_level(speed, pitch), pose=_pose(height, pitch)))
    lines = _new_lines(result)
    lay, gamma = found[-1]["layout"], found[-1]["gamma"]
    kj = _lift_drag(found[-1]["wrench"][:3], pitch)[1]
    kj_image = _lift_drag(found[-1]["image_wrench"][:3], pitch)[1]
    te = np.asarray(gamma)[lay.te_ring]
    y, w = lay.strip_point[:, 1], lay.strip_width_m
    h, rho = W5_DEPTH_C * WING_CHORD_M, 1000.0
    # The speed of k0 of the code: the speed of the case, or the low speed of the build (plan
    # ruling P4), from the one rule of the build (`wave_setup`).
    setup = wave_setup(sim.layout, sim.solve)
    if setup is None:
        raise ValueError("W3 needs a build with free_surface='wave' (no wave setup)")
    k0_speed = max(speed, setup.min_speed_ms)
    kappa = G / k0_speed**2
    d4 = _wu_d4(y - 0.5 * w, y + 0.5 * w, te, h, kappa, rho)
    d23 = _wu_d23(y - 0.5 * w, y + 0.5 * w, te, h, rho)
    referenced = d4 + 2.0 * d23
    return {"chord_froude": froude, "speed_ms": speed, "k0_speed_ms": k0_speed, "kappa": kappa,
            "wave_min_speed_ms": min_speed, "kj_wave_drag_n": kj, "kj_image_drag_n": kj_image,
            "wu_d4_n": d4, "wu_d2_d3_n": d23, "wu_d4_plus_2_d23_n": referenced,
            "kj_over_d4_plus_2_d23": kj / referenced, "kj_over_d4": kj / d4,
            "kj_image_over_d2_d3": kj_image / d23,
            "code_total_n": kj_image + kj, "wu_total_n": d23 + d4,
            "code_total_over_wu_total": (kj_image + kj) / (d23 + d4), "health": lines}


def w3_wave_drag(coarse: bool) -> dict[str, Any]:
    """W3 (record, no band): the wave drag of the W5 wing (mesh `W5_MESH`, pitch `W5_PITCH_DEG`,
    h = 1 c) at the chord Froude numbers of Table 5.2: the Kutta-Joukowski force of the wave
    velocity at the middles of the bound segments (`loads` with and without it, same gamma),
    along the flight, against wu1953 on the same circulation (the trailing-edge ring gamma of
    each strip, constant over the strip, at the depth of the quarter chord), at the k0 of the
    code (the speed of the case, or the low speed of P4 when the build clamps it).

    wu1953 eq. (29) (D4) is the drag of the wave potential phi_4, taken about the image of
    eq. (28) (D2 + D3: it cancels D1 as h -> 0). D4 tends to -2 (D2 + D3) as kappa -> 0 (the
    substitution mu = kappa sec^2 near theta = pi/2; `_wu_self_test`), so the total
    D2 + D3 + D4 of wu1953 tends to -(D2 + D3) at high speed. The record measures the
    Kutta-Joukowski drag of the code's image velocity at the same gamma against D2 + D3: the
    ratio is about -1, so the code's "image" mode is the image of that high-speed limit, the
    opposite of the image of eq. (28). Taken about the code's image, the wave drag of wu1953 is
    D2 + D3 + D4 - (-(D2 + D3)) = D4 + 2 (D2 + D3) (eq. (29) re-referenced: an analysis of
    this script, not a formula of wu1953). The record states first the total free-surface
    drag, the code's image plus wave KJ drag over D2 + D3 + D4 (Denis 2026-12-09, stage 5
    decisions item 2), then the wave KJ drag over D4 + 2 (D2 + D3) and over D4. Stated limit: wu1953
    collapses the chord to a lifting line (no phase along x of the chord); the code keeps the
    chord."""
    data = json.loads((DATA / "walree1999_table52.json").read_text())
    froudes = data["chord_froude"][:1] if coarse else data["chord_froude"]
    rows = []
    for froude in froudes:
        row = _w3_row(froude, coarse, None)
        rows.append(row)
        if row["k0_speed_ms"] > row["speed_ms"]:
            rows.append(_w3_row(froude, coarse, 0.99 * row["speed_ms"]))
        for r in rows[-2 if row["k0_speed_ms"] > row["speed_ms"] else -1:]:
            print(f"w3: Fn {froude} (k0 speed {r['k0_speed_ms']:.3f}): KJ "
                  f"{r['kj_wave_drag_n']:.4f} N, D4 {r['wu_d4_n']:.4f} N, D4 + 2 (D2+D3) "
                  f"{r['wu_d4_plus_2_d23_n']:.4f} N, "
                  f"image KJ / (D2+D3) {r['kj_image_over_d2_d3']:.4f}", flush=True)
    return {"rows": rows, "self_test": _wu_self_test(), "pitch_deg": W5_PITCH_DEG,
            "mesh": list(W5_MESH)}


# M2: morch1992 tandem (walree1999 Fig. 3.16)


M2_FRONT_DEG = (0.0, 4.0)
M2_AFT_DEG = 2.0


def m2_tandem(coarse: bool) -> dict[str, Any]:
    """M2 (record): the aft foil of the tandem of `morch_tandem.py` with and without the forward
    foil, lift and drag ratios (walree1999 eq. 3.7) at each spacing and each panel of Fig. 3.16
    (depth and speed of the data file), "wave", reference engine, with each forward foil angle
    of `M2_FRONT_DEG` (Fig. 3.16 does not give it). Stated limit: the two foils are at one depth
    with one span, so the straight wake of the forward foil (a captive case) passes the aft
    lattice at a few mm; the aft foil reads the trailing legs of the forward foil at the
    distance of its own collocation points (no roll-up, no displacement of the wake sheet,
    `walree1999` md line 2583)."""
    hs = _hs()
    data = json.loads((DATA / "morch1992_tandem.json").read_text())
    tandem = _import("morch_tandem").tandem
    panels = {k: v for k, v in data["panels"].items() if not coarse or k == "a"}
    spacings = data["spacings_m"][:1] if coarse else data["spacings_m"]
    found: dict[str, Any] = {}
    for key, panel in panels.items():
        speed, depth = panel["speed_ms"], panel["h_m"]
        pose = _pose(-depth)
        out: dict[str, Any] = {}
        for front in M2_FRONT_DEG[:1] if coarse else M2_FRONT_DEG:
            def aft(spacing: float | None, front: float = front, speed: float = speed,
                    pose: dict[Any, float] = pose) -> tuple[float, float, list[str]]:
                craft, solve = tandem(spacing, front, M2_AFT_DEG, speed)
                solve = _surface(solve.with_(engine="reference"), "wave", coarse)
                sim = hs.build(craft, hs.mesh(craft, solve), solve)
                result = sim.captive(hs.Captive({hs.flight.surge: speed}, pose=pose))
                lift, drag = _lift_drag(result.wrench(craft.part("aft")).force_n, 0.0)
                return lift, drag, _new_lines(result)
            alone_lift, alone_drag, lines = aft(None)
            rows = []
            for k, spacing in enumerate(spacings):
                lift, drag, more = aft(spacing)
                measured = panel["experiment"][k]
                rows.append({"spacing_m": spacing, "x_over_bt": spacing / data["span_m"],
                             "c_lr": lift / alone_lift, "c_dr": drag / alone_drag,
                             "measured_c_lr": measured["c_lr"], "measured_c_dr": measured["c_dr"],
                             "health": more})
            out[f"front {front:g} deg"] = {"alone_lift_n": alone_lift, "alone_drag_n": alone_drag,
                                           "alone_health": lines, "rows": rows}
            print(f"m2: panel {key} front {front:g}: C_Lr " + ", ".join(
                f"{r['c_lr']:.3f}/{r['measured_c_lr']:.3f}" for r in rows), flush=True)
        found[key] = {"speed_ms": speed, "h_m": depth, "fn_h": speed / math.sqrt(G * depth),
                      "runs": out}
    return {"panels": found, "aft_deg": M2_AFT_DEG}


# M3: day2019 Moth


def m3_moth(coarse: bool) -> dict[str, Any]:
    """M3 (record): the Moth T-foil of `day2019_moth.py` at the immersions 457 and 100 mm,
    incidence 0, flap 0 and 6 deg, at the speeds of Fig. 9, "wave", lattice lift, reference
    engine: the lift area L / (0.5 rho V^2) against the digitised points; the ratios
    shallow / deep and the flap increment shallow / deep."""
    hs = _hs()
    data = json.loads((DATA / "day2019_moth.json").read_text())
    loaded = _load("day2019_moth")
    craft, solve = loaded.craft, loaded.solve
    flap = craft.thing("flap", hs.Flap)
    speeds = (4.0,) if coarse else (3.0, 3.5, 4.0, 4.5)
    rows = []
    for speed in speeds:
        setting = _surface(solve.with_(
            dt_s=0.095 / (4 * speed), reference_speed_ms=speed,
            speed_range_ms=(0.95 * speed, 1.05 * speed), engine="reference"), "wave", coarse)
        sim = hs.build(craft, hs.mesh(craft, setting), setting)
        row: dict[str, Any] = {"speed_ms": speed}
        for flap_deg in (0.0, 6.0):
            for immersion in ("457", "100"):
                result = sim.captive(hs.Captive({hs.flight.surge: speed},
                                                {flap.angle: math.radians(flap_deg)},
                                                pose=_pose(-int(immersion) / 1000.0)))
                area = _lift_drag(result.total_wrench_body, 0.0)[0] / (
                    0.5 * setting.density_kgm3 * speed**2)
                measured = next((p["lift_area_m2"] for p in data[f"flap_{flap_deg:g}"][immersion]
                                 if p["speed_ms"] == speed), None)
                row[f"flap {flap_deg:g} h {immersion}"] = {
                    "area_m2": area, "measured_m2": measured,
                    "health": _new_lines(result)}
        for flap_deg in (0.0, 6.0):
            deep = row[f"flap {flap_deg:g} h 457"]
            ours = row[f"flap {flap_deg:g} h 100"]["area_m2"] / deep["area_m2"]
            a, b = (row[f"flap {flap_deg:g} h {h}"]["measured_m2"] for h in ("100", "457"))
            row[f"ratio flap {flap_deg:g}"] = {
                "model": ours, "measured": None if a is None or b is None else a / b}
        inc = {h: row[f"flap 6 h {h}"]["area_m2"] - row[f"flap 0 h {h}"]["area_m2"]
               for h in ("100", "457")}
        meas = {h: (None if row[f"flap 6 h {h}"]["measured_m2"] is None
                    or row[f"flap 0 h {h}"]["measured_m2"] is None
                    else row[f"flap 6 h {h}"]["measured_m2"] - row[f"flap 0 h {h}"]["measured_m2"])
                for h in ("100", "457")}
        row["flap increment ratio"] = {
            "model": inc["100"] / inc["457"],
            "measured": (meas["100"] / meas["457"] if meas["100"] is not None
                         and meas["457"] is not None else None)}
        rows.append(row)
        print(f"m3: {speed} m/s flap increment shallow/deep {row['flap increment ratio']}",
              flush=True)
    return {"rows": rows}


# M4: martinezbarbera2025 kitefoil, shallow rows


def m4_kitefoil(coarse: bool) -> dict[str, Any]:
    """M4 (record): the typed kitefoil (tables `tripped`, lift "factors", reference engine,
    "wave") at each shallow row of `martinezbarbera2025_shallow.json` and at its deep row (h_c
    9.5): the lift coefficient (earth up, S of the data file) and the ratio shallow / deep, model
    against the tank. The body origin O_b is O_w (the data file): its depth is h_c times the
    mean chord, so the height is -h_c c at each pitch; the pitch is the incidence alpha."""
    hs = _hs()
    data = json.loads((DATA / "martinezbarbera2025_shallow.json").read_text())
    deep = json.loads((DATA / "martinezbarbera2025_deep.json").read_text())
    typed = _module("built_crafts")
    project = typed.typed_project("kitefoil")
    craft, solve = project.craft, project.solve
    tables = typed.typed_tables("kitefoil")
    water = deep["water"]
    setting = _surface(solve.with_(density_kgm3=water["density_kgm3"],
                                   viscosity_m2s=water["viscosity_m2s"], tables=tables,
                                   transition="tripped", lift="factors", engine="reference"),
                       "wave", coarse)
    sim = hs.build(craft, hs.mesh(craft, solve), setting)
    area, chord = data["reference_area_m2"], data["mean_chord_m"]
    shallow = [r for r in data["rows"] if r["h_c"] < data["deep_h_c"]]
    if coarse:
        shallow = shallow[:2]
    cache: dict[tuple[float, float, float], dict[str, Any]] = {}

    def case(alpha: float, h_c: float, speed: float) -> dict[str, Any]:
        key = (alpha, h_c, speed)
        if key not in cache:
            pitch = math.radians(alpha)
            result = sim.captive(hs.Captive(_level(speed, pitch), pose=_pose(-h_c * chord, pitch)))
            lift, drag = _lift_drag(result.total_wrench_body, pitch)
            q = 0.5 * water["density_kgm3"] * speed**2 * area
            cache[key] = {"cl": lift / q, "cd": drag / q, "health": _new_lines(result)}
        return cache[key]

    found = []
    for row in shallow:
        pair = next((r for r in deep["rows"] if r["alpha_deg"] == row["alpha_deg"]
                     and r["speed_ms"] == row["speed_ms"]), None)
        if pair is None:
            continue
        ours = case(row["alpha_deg"], row["h_c"], row["speed_ms"])
        base = case(row["alpha_deg"], data["deep_h_c"], row["speed_ms"])
        found.append({"alpha_deg": row["alpha_deg"], "h_c": row["h_c"],
                      "speed_ms": row["speed_ms"], "cl": ours["cl"], "cl_deep": base["cl"],
                      "ratio": ours["cl"] / base["cl"] if base["cl"] else None,
                      "measured_ratio": row["cl"] / pair["cl"] if pair["cl"] else None,
                      "measured_cl": row["cl"], "measured_cl_deep": pair["cl"],
                      "health": ours["health"]})
    print(f"m4: {len(found)} rows", flush=True)
    return {"rows": found, "lift": "factors", "transition": "tripped"}


# S1: the step time on the final tree; S2: the Warp residual in heave and roll


S1_SETTINGS = ("--craft", "minipoc", "--speeds", "6", "--lift", "factors", "--height-m", "0.15")


def s1_step_time(store: Path, coarse: bool) -> dict[str, Any]:
    """S1 on the final tree: `scripts/measure_step.py` in its own process, the settings of task
    11 (MiniPOC, 6 m/s, factors, ride height 0.15 m, 100 warm and 1000 timed steps) with
    "none", "image", "wave" and "wave" with "coupled". Gate `S1_GATE_MS` on "wave"; `S1_RULING`
    gives its state (it passes after kernel joining, 19.41)."""
    import os
    import tempfile

    found: dict[str, Any] = {}
    runs = (("none", "factors"), ("image", "factors"), ("wave", "factors"), ("wave", "coupled"))
    for surface, lift in runs[2:3] if coarse else runs:
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "step.json"
            settings = [a if a != "factors" else lift for a in S1_SETTINGS]
            command = [sys.executable, str(ROOT / "scripts" / "measure_step.py"), "--store",
                       str(store), "--out", str(out), *settings, "--free-surface", surface]
            if coarse:
                command += ["--warm", "5", "--steps", "20"]
            load = list(os.getloadavg())
            subprocess.run(command, cwd=ROOT, check=True)
            measured = json.loads(out.read_text())
        tree = _version()
        source = subprocess.run(["git", "status", "--porcelain", "--", "src"], cwd=ROOT,
                                capture_output=True, text=True, check=True).stdout.strip()
        found[f"{surface} {lift}"] = {"measured": measured, "load_average_before": load,
                                      "median_ms": _median_of(measured),
                                      "commit": tree["commit"], "changed": tree["changed"],
                                      "new": tree["new"], "src_differs_from_commit": bool(source)}
        print(f"s1: {surface} {lift} done", flush=True)
    found["gate_ms"] = S1_GATE_MS
    found["ruling"] = S1_RULING
    return found


def _median_of(measured: dict[str, Any]) -> float:
    """The median step time (ms, `percentiles.p50`) of the one case of a `measure_step.py`
    record."""
    (case,) = measured["cases"].values()
    return float(case["percentiles"]["p50"])


@contextmanager
def _device_residuals(sim: Any) -> Iterator[list[float]]:
    """The solve residual of each step of the GPU engine (`DeviceStepOutput.residual`)."""
    device = sim._engine._engine
    found: list[float] = []
    original = device.finish

    def wrapped(pending: Any) -> Any:
        out = original(pending)
        found.append(float(getattr(out, "residual", math.nan)))
        return out

    device.finish = wrapped
    try:
        yield found
    finally:
        del device.finish


def s2_residual(store: Path, coarse: bool) -> dict[str, Any]:
    """S2 (record, compared with the band of the residual line 1e-5 of the engine): the MiniPOC
    with "wave" on the GPU engine, trimmed at 6 m/s and `MINIPOC_HEIGHT_M`, then two marches from
    that trim: a heave of +-0.5 chord of the front foil and a roll of +-10 deg, each a sine of
    1 Hz for 2 s (no source for the frequency). The largest solve residual of the steps, the
    count of steps above 1e-5, and the iteration count (fixed, `device.solve.ITERATIONS`)."""
    hs = _hs()
    from hydrosandbox.case.laws import Sine
    from hydrosandbox.solver.device.solve import ITERATIONS

    sim, craft, _, _, problem = _minipoc(store, "wave", coarse)
    trim = _minipoc_trim(problem, craft, 6.0, "wave")
    pitch = float(trim[hs.flight.pitch])
    lay = sim.layout
    front = _foils(craft)[0].name
    chord = float(lay.strip_chord_m[lay.strip_part == lay.part_names.index(front)].mean())
    duration = 0.4 if coarse else 2.0
    omega = 2.0 * math.pi
    base = _trim_motion(trim)
    cases = {
        "heave": {**base, hs.flight.heave: Sine(base[hs.flight.heave], 0.5 * chord * omega,
                                                1.0, math.pi / 2.0)},
        "roll": {**base, hs.flight.roll_rate: Sine(0.0, math.radians(10.0) * omega, 1.0,
                                                   math.pi / 2.0)},
    }
    found: dict[str, Any] = {"front_foil": front, "chord_m": chord, "iterations": ITERATIONS,
                             "trim_pitch_deg": math.degrees(pitch), "band": 1e-5}
    for name, motion in cases.items():
        with _device_residuals(sim) as residuals:
            result = sim.prescribed(hs.Prescribed(motion, dict(trim.angles), duration_s=duration,
                                                  pose=_pose(MINIPOC_HEIGHT_M, pitch)))
        finite = [r for r in residuals if math.isfinite(r)]
        found[name] = {"steps": len(residuals), "largest": max(finite, default=math.nan),
                       "above_band": sum(r > 1e-5 for r in finite),
                       "not_finite": len(residuals) - len(finite),
                       "health": _new_lines(result)[:20]}
        print(f"s2: {name} largest residual {found[name]['largest']:.2e}", flush=True)
    return found


# B1 to B3: trims, the roll pole, the height derivative


B2_SPEEDS_MS = (3.0, 4.5, 6.0)


def _roll_pole(model: Any) -> dict[str, Any]:
    """The spectrum of `model.a` with, for each eigenvalue, the share of the roll rate p (state
    3) and of the roll angle (state 6) in its unit eigenvector. The roll pole: the eigenvalue
    with the largest share of p (the roll subsidence); also the eigenvalue with the largest
    share of the roll angle. The two runs are compared mode by mode on these shares (the same
    rule on each run), not by the place in the list."""
    import numpy as np

    values, vectors = np.linalg.eig(np.asarray(model.a))
    vectors = vectors / np.linalg.norm(vectors, axis=0)
    spectrum = [{"real": float(values[k].real), "imag": float(values[k].imag),
                 "p_share": float(abs(vectors[3, k]) ** 2),
                 "roll_share": float(abs(vectors[6, k]) ** 2)} for k in range(len(values))]
    by_p = max(spectrum, key=lambda e: e["p_share"])
    by_roll = max(spectrum, key=lambda e: e["roll_share"])
    return {"real": by_p["real"], "imag": by_p["imag"], "p_share": by_p["p_share"],
            "roll_angle_mode": by_roll, "spectrum": spectrum}


def b_trims(store: Path, coarse: bool) -> dict[str, Any]:
    """B2 (record): the MiniPOC trims (GPU engine) at `B2_SPEEDS_MS` with "none", "image" and
    "wave" (ride height `MINIPOC_HEIGHT_M` with a free surface): each trimmed value. The pins
    are those of S1 (`scripts/measure_step.py`): flap 0 and yaw 0, so the trim sets the pitch,
    the rake of the elevator and the thrust (the "flap" of the design check is read as the
    control that the trim sets). B1 (record):
    the roll pole of the linear model at 6 m/s (`linearize`, `linear_model`) with "none" and
    "wave", and for the reference boat (`_boat_roll`). B3 (record): the height derivative of
    the lift of each foil at the 6 m/s trim with "image" and "wave": the central difference of
    captive cases at +-5 mm (GPU engine, straight wake, flow only), the same for the body `Fz`
    of the whole craft, and the column `flight.height` of the Jacobian with "wave" (whole
    craft: settled marches, the terms, the weight and the buoyancy clipped at the plane, plan
    task 7). The two are not the same quantity: the column holds the statics and the march
    wake."""
    hs = _hs()
    from hydrosandbox.sim.linear import linear_model

    found: dict[str, Any] = {"b2": {}, "b1": {}, "b3": {}}
    speeds = (6.0,) if coarse else B2_SPEEDS_MS
    for surface in ("none", "image", "wave"):
        sim, craft, _, _, problem = _minipoc(store, surface, coarse)
        for speed in speeds:
            key = f"{surface} {speed:g} m/s"
            try:
                trim = _minipoc_trim(problem, craft, speed, surface)
            except Exception as error:  # noqa: BLE001 - a trim that fails is a record
                found["b2"][key] = _trim_failure(error, sim, craft, problem, speed, surface)
                continue
            found["b2"][key] = {"values": {h.name: float(v) for h, v in trim.values.items()},
                                "thrust_needed_n": float(trim.thrust_needed_n),
                                "health": list(trim.health)}
            if speed != 6.0:
                continue
            jac = None
            if surface in ("none", "wave"):
                jac = sim.linearize(trim)
                model = linear_model(trim, jac)
                found["b1"][surface] = {"roll_pole": _roll_pole(model),
                                        "health": list(model.health)}
                if hs.flight.height in jac.columns:
                    j = jac.columns.index(hs.flight.height)
                    found["b3"].setdefault(surface, {})["jacobian_height_column"] = [
                        float(v) for v in __import__("numpy").asarray(jac.matrix)[:, j]]
            if surface != "none":
                pitch = float(trim[hs.flight.pitch])
                results = [sim.captive(hs.Captive(_trim_motion(trim), dict(trim.angles),
                                                  pose=_pose(MINIPOC_HEIGHT_M + step, pitch)))
                           for step in (0.005, -0.005)]
                derivative = {foil.name: (_lift_drag(results[0].wrench(foil).force_n, pitch)[0]
                                          - _lift_drag(results[1].wrench(foil).force_n, pitch)[0])
                              / 0.01 for foil in _foils(craft)}
                block = found["b3"].setdefault(surface, {})
                block["dlift_dheight_n_per_m"] = derivative
                block["captive_total_dfz_dheight_n_per_m"] = float(
                    (results[0].total_wrench_body[2] - results[1].total_wrench_body[2]) / 0.01)
                block["captive_dfz_dheight_n_per_m_by_part"] = _dfz_by_part(craft, results)
                if jac is not None:
                    block["jacobian_height_split"] = _height_split(trim, jac)
        if surface == "image" and not coarse:
            found["b2_check"] = _b2_check(sim, craft, problem)
        print(f"b: {surface} done", flush=True)
    found["b2_speed_range_ms"] = list(_minipoc_speed_range())
    found["b1_boat"] = _boat_roll(coarse)
    return found


B2_CHECK_HEIGHTS_M = (0.10, 0.05)
"""The lower height pins of the B2 check at 3 m/s with "image" (controller ruling, task 12 fix
round 1). No source."""


def _minipoc_speed_range() -> tuple[float, float]:
    hs = _hs()
    loaded = hs.load(str(ROOT / "vessels" / "minipoc" / "minipoc.py"), params={})
    return tuple(loaded.solve.speed_range_ms)


def _foil_depths(sim: Any, craft: Any, height: float, pitch: float) -> dict[str, Any]:
    """The depth below calm water of the strip points of each foil at the pose (height, pitch,
    roll 0): `-height + down . p`, down = (-sin pitch, 0, cos pitch) (decision D3). The strip
    points are those of the layout (joint angles at 0: the rake of the elevator is not in it; a
    stated limit, about 1 mm per 0.1 rad over the elevator chord)."""
    import numpy as np

    lay = sim.layout
    down = np.array([-math.sin(pitch), 0.0, math.cos(pitch)])
    out = {}
    for foil in _foils(craft):
        sel = lay.strip_part == lay.part_names.index(foil.name)
        depth = -height + np.asarray(lay.strip_point)[sel] @ down
        out[foil.name] = {"shallowest_m": float(depth.min()), "mean_m": float(depth.mean())}
    return out


def _trim_failure(error: Exception, sim: Any, craft: Any, problem: Any, speed: float,
                  surface: str) -> dict[str, Any]:
    """The record of a trim that fails: the full error text, the data of `TrimFailed` (each
    iterate of stage 1: the values and the rows), for each iterate the depth of the foils, and
    the health lines of a captive solve at the iterate (the same solve as stage 1)."""
    from hydrosandbox.health import texts

    data = dict(getattr(error, "data", {}) or {})
    history = list(data.pop("history", []))
    names = {str(h): h for h in (*problem.unknowns(_b2_pins(craft, speed, surface), {}),
                                 *_b2_pins(craft, speed, surface))}
    iterates = []
    for item in history:
        values = item["values"]
        found = {**item}
        pitch = values.get(str(_hs().flight.pitch), values.get("pitch", 0.0))
        height = values.get(str(_hs().flight.height), values.get("height", MINIPOC_HEIGHT_M))
        found["foil_depths"] = _foil_depths(sim, craft, height, pitch)
        try:
            _, health = problem.captive_solve({names[k]: v for k, v in values.items()
                                               if k in names})
            found["health"] = list(texts(health, steps=False))
        except Exception as fault:  # noqa: BLE001 - the iterate is a record
            found["health"] = [f"captive solve at the iterate: {type(fault).__name__}: {fault}"]
        iterates.append(found)
    return {"error": f"{type(error).__name__}: {error}", "data": data, "iterates": iterates}


def _b2_pins(craft: Any, speed: float, surface: str, height: float = MINIPOC_HEIGHT_M
             ) -> dict[Any, float]:
    hs = _hs()
    pins = {hs.flight.speed: speed, craft.thing("flap_port", hs.Flap).command: 0.0,
            craft.thing("yaw_port", hs.Joint).command: 0.0}
    if surface != "none":
        pins[hs.flight.height] = height
    return pins


def _b2_check(sim: Any, craft: Any, problem: Any) -> dict[str, Any]:
    """The decisive check of B2 (controller ruling, task 12 fix round 1): the 3 m/s MiniPOC
    trim with "image" at the height `MINIPOC_HEIGHT_M` and at `B2_CHECK_HEIGHTS_M`, with every
    iterate of stage 1 and the depth of the foils at each iterate (`_trim_failure`; the
    height `MINIPOC_HEIGHT_M` is the B2 row "image 3 m/s"). The trim code is not changed."""
    found: dict[str, Any] = {}
    for height in B2_CHECK_HEIGHTS_M:
        key = f"image 3 m/s height {height:g} m"
        try:
            trim = problem.solve(_b2_pins(craft, 3.0, "image", height))
        except Exception as error:  # noqa: BLE001 - a trim that fails is a record
            found[key] = _trim_failure(error, sim, craft, problem, 3.0, "image")
            found[key]["pinned_height_m"] = height
            print(f"b2 check: {key}: {str(error)[:120]}", flush=True)
            continue
        pitch = float(trim[_hs().flight.pitch])
        found[key] = {"pinned_height_m": height,
                      "values": {h.name: float(v) for h, v in trim.values.items()},
                      "health": list(trim.health),
                      "foil_depths": _foil_depths(sim, craft, height, pitch)}
        print(f"b2 check: {key}: trimmed, pitch {pitch:.4f}", flush=True)
    return found


def _dfz_by_part(craft: Any, results: Sequence[Any]) -> dict[str, float]:
    """The captive dFz / dheight (body Fz, N/m) of each lifting part and pod (the +-5 mm
    difference of B3); the parts with no wrench (propellers, sensors) are not in it."""
    from hydrosandbox.errors import UnknownKeys

    out = {}
    for part in craft.parts:
        try:
            ends = [float(r.wrench(part).force_n[2]) for r in results]
        except UnknownKeys:
            continue
        out[part.name] = (ends[0] - ends[1]) / 0.01
    out["sum"] = sum(out.values())
    return out


def _height_split(trim: Any, jac: Any) -> dict[str, Any]:
    """The column `flight.height` of the Jacobian (wave) split as `linearize` makes it: the
    held-statics part (the weight and the buoyancy clipped at the moved pose, `_statics`, the
    same step `HEIGHT_STEP_M`), the terms part (junction, pod and propeller terms with the strut
    drag at the waterline, `with_terms` on a zero wrench), and the flow part (the settled
    marches: the column minus the two). The flow part is the one to compare with the captive
    dFz (the captive case has a straight wake and no settle)."""
    import numpy as np

    from hydrosandbox.sim.linearize import HEIGHT_STEP_M, _moved_pose, _statics
    from hydrosandbox.sim.trim import problem_of, with_terms

    hs = _hs()
    problem = problem_of(trim)
    h = HEIGHT_STEP_M
    statics, terms = [], []
    for sign in (1.0, -1.0):
        at, attitude = _moved_pose(trim, hs.flight.height, sign * h)
        statics.append(_statics(trim, dict(trim.angles), at, attitude))
        terms.append(with_terms(problem, np.zeros(6), trim.nu, dict(trim.angles), trim.speeds,
                                at))
    column = np.asarray(jac.matrix)[:, jac.columns.index(hs.flight.height)]
    held = (statics[0] - statics[1]) / (2.0 * h)
    added = (terms[0] - terms[1]) / (2.0 * h)
    return {"column": column.tolist(), "held_statics": held.tolist(), "terms": added.tolist(),
            "flow": (column - held - added).tolist(), "step_m": h}


BOAT_HEIGHT_M = 0.30
"""The height of the reference boat with a free surface: that of `tests/sim/test_linearize.py`
(`SURFACE_HEIGHT_M`: the foils under calm water, the struts through the plane)."""


def _boat_roll(coarse: bool) -> dict[str, Any]:
    """B1 for the reference boat (`hs.reference_boat()`, the solve and the pins of
    `tests/trim_craft.py`, the tables `tripped`, GPU engine) at 6 m/s with "none" and "wave"
    (height `BOAT_HEIGHT_M`): the roll pole of the linear model (`_roll_pole`)."""
    hs = _hs()
    from hydrosandbox.sim.linear import linear_model

    trim_craft = _module("trim_craft")
    found: dict[str, Any] = {}
    for surface in ("none", "wave"):
        settings = _surface(trim_craft.boat_solve(transition="tripped"), surface, coarse)
        setup = trim_craft.boat_craft(engine="warp", settings=settings)
        pins = dict(setup.pins)
        if surface != "none":
            pins[hs.flight.height] = BOAT_HEIGHT_M
        try:
            trim = setup.sim.trim_problem(motion=hs.STRAIGHT, ties=setup.ties).solve(pins)
            model = linear_model(trim, setup.sim.linearize(trim))
        except Exception as error:  # noqa: BLE001 - a trim that fails is a record
            found[surface] = {"error": f"{type(error).__name__}: {error}"[:400]}
            continue
        found[surface] = {"roll_pole": _roll_pole(model), "health": list(model.health)[:20],
                          "pitch_deg": math.degrees(float(trim[hs.flight.pitch]))}
    return found


# The page


def _f(value: Any, digits: int = 4) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.{digits}g}"
    return str(value)


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header),
            *("| " + " | ".join(row) + " |" for row in rows), ""]


def _run_line(part: dict[str, Any]) -> str:
    v = part.get("version", {})
    return (f"Run: commit {v.get('commit')}, changed {len(v.get('changed', []))} tracked "
            f"file(s), {v.get('date')}, load {_f(v.get('load_average', [None])[0], 3)}, "
            f"{_f(part.get('wall_s'), 4)} s.")


def _tree(value: dict[str, Any]) -> str:
    tracked = ("tracked files as the commit" if not value["changed"]
               else "tracked files changed: " + ", ".join(value["changed"]))
    new = f"; {len(value['new'])} new file(s)" if value["new"] else ""
    source = "; src/ differs" if value["src_differs_from_commit"] else "; src/ as the commit"
    return tracked + new + source


def _s1_section(s1: dict[str, Any]) -> list[str]:
    rows = [[name, _f(value["median_ms"]), value["commit"], _tree(value),
             _f(value["load_average_before"][0], 3)]
            for name, value in s1.items() if isinstance(value, dict) and "median_ms" in value]
    return ["## S1: step time on the final tree (gate 4 ms on \"wave\")", "", _run_line(s1), "",
            *_table(["case", "median ms", "commit", "tree", "load before"], rows),
            f"Gate: {S1_GATE_MS} ms on \"wave factors\". {S1_RULING}", ""]


def _by_seed(values: Sequence[float], digits: int = 3) -> str:
    return ", ".join(_f(v, digits) for v in values)


def _w2_section(w2: dict[str, Any]) -> list[str]:
    table, corner = w2["table_at_craft_pairs"], w2["near_track_corner"]
    segment, seeds = w2["segment_record"], _by_seed(w2["seeds"])
    return ["## W2: the wave table against the direct kernel (table check, no run here)", "",
            (f"Table key {w2['table_key']}, seeds {seeds}. {table['pairs']} craft pairs per "
             f"seed: worst {_by_seed(table['worst_by_seed'])}, p99 "
             f"{_by_seed(table['p99_by_seed'])}, {table['above_band']} above the band "
             f"{_f(w2['band'], 2)}: {'PASS' if w2['pass'] else 'FAIL'}. Source: {w2['source']}."),
            "",
            (f"Stated limit, the near-track corner: {_by_seed(corner['above_band_by_seed'])} of "
             f"{corner['pairs']} pairs above the band, worst "
             f"{_by_seed(corner['worst_by_seed'])} ({corner['worst_at']}); the misses: "
             f"{corner['misses']}; {corner['stated_limit']}."), "",
            (f"Stated limit, the segment record (table and span rule against 64 span points): "
             f"{_by_seed(segment['above_band_by_seed'])} of {segment['segments']} segments "
             f"above the band, worst {_by_seed(segment['worst_by_seed'])} "
             f"({segment['worst_at']}); the misses: {segment['misses']}; "
             f"{segment['stated_limit']}."), ""]


def _w5_row(r: dict[str, Any]) -> list[str]:
    band = ("yes" if r["banded"] else
            "record, no clamp of k0" if "wave_min_speed_ms" in r else "record")
    if r.get("outside_table_range"):
        band += "; outside the table range (scale-free)"
    return [_f(r["chord_froude"]), "x".join(map(str, r["mesh"])), _f(r["pitch_deg"]),
            _f(r["c_zr"]), _f(r["walree_c_zr"]), f"{100 * r['c_zr_error']:+.2f} %",
            _f(r["c_xr"]), _f(r["walree_c_xr"]), _f(r.get("b_at_case_speed")), band]


def _w5_range_lines(w5: dict[str, Any]) -> list[str]:
    span = w5["table_range"]
    crafts = [f"{name} {_f(c['lowest_fn_c'], 3)} (P4 speed {_f(c['p4_speed_ms'], 3)} m/s; "
              + ", ".join(f"{f} c {_f(v['mean_chord_m'], 4)} m: {_f(v['fn_c_at_p4'], 3)}"
                          for f, v in c["foils"].items()) + ")"
              for name, c in w5["crafts"].items()]
    lowest = min(r["chord_froude"] for r in w5["rows"])
    outside = [r["chord_froude"] for r in w5["rows"] if r["banded"] and r["outside_table_range"]]
    where = (f"At Fn_c {', '.join(_f(f) for f in sorted(set(outside)))} the row is outside the "
             "b axis at any model scale: the build clamps k0 at the P4 speed, the row with no "
             "clamp reads b at the end of the axis." if outside else
             f"Each banded row is inside the b axis (Fn_c {_f(lowest)} and up): the table of "
             "the stage 5 decisions (U_LOW_MS 2.0 m/s, Denis 2026-12-09, item 1) was widened "
             "for this. The health lines below name each read out of the range of any axis.")
    return [
        (f"Table range (scale-free): b = k0 dy = (dy/c) / Fn_c^2 with dy/c "
         f"{_f(span['dy_max_over_c'], 4)} (strip points of the wing); b_max of FULL_GRID "
         f"{_f(span['b_max'], 4)}. The wing is inside the b axis from Fn_c "
         f"{_f(span['fn_c_lowest_inside'], 3)}. {where}"),
        "",
        ("Fn_c of the project crafts at their P4 speeds (lowest over the foils; the mean "
         "chord of each foil): " + "; ".join(crafts) + f". Fn_c {_f(lowest)} is "
         + ("below each of them." if all(c["lowest_fn_c"] > lowest
                                         for c in w5["crafts"].values())
            else "NOT below each of them.")
         + "".join(f" The block of {name} was made apart from the run above: {c['made_apart']}"
                   for name, c in w5["crafts"].items() if c.get("made_apart"))),
    ]


def _w5_section(w5: dict[str, Any]) -> list[str]:
    lines = sorted({line for r in w5["rows"] for c in r["cases"].values()
                    for line in c["health"]})
    return ["## W5: walree1999 Table 5.2, C_Zr = wave / image (band 1 %)", "",
            _run_line(w5), "",
            *_table(["Fn_c", "mesh", "pitch deg", "C_Zr", "walree", "error", "C_Xr",
                     "walree C_Xr", "b at U", "band"], [_w5_row(r) for r in w5["rows"]]),
            (f"Worst banded C_Zr error {100 * w5['worst_c_zr_error']:.2f} %: "
             f"{'PASS' if w5['pass'] else 'FAIL'}."), "",
            *([] if w5["pass"] else [f"Ruling (a strict expected failure): {W5_RULING}", ""]),
            *_w5_range_lines(w5), "",
            "Health lines: " + ("; ".join(lines) if lines else "none") + ".", ""]


def _depth_froude(speed_fps: float) -> float:
    """Fn_h = V / sqrt(g h), h the water depth of tank no. 2 (`M1_TANK_DEPTH_FT`). The critical
    speed of wadlin1955 (md line 163, V_c; lines 578 to 592) is Fn_h = 1."""
    return speed_fps * FPS / math.sqrt(G * M1_TANK_DEPTH_FT * FPS)


def _m1_band(r: dict[str, Any]) -> str:
    if not r["banded"]:
        return "record"
    return ("yes, strict xfail (ruling)" if (r["speed_fps"], r["depth_c"]) in M1_FAILED
            else "yes")


def _m1_section(m1: dict[str, Any]) -> list[str]:
    rows = [[_f(r["speed_fps"]), _f(_depth_froude(r["speed_fps"]), 3), _f(r["depth_c"]),
             _f(r["ratio_to_4_09"]), _f(r["measured"]),
             "-" if "error" not in r else f"{100 * r['error']:+.2f} %",
             _f(r["ratio_to_3_09"]), str(r["how"]), _m1_band(r)]
            for r in m1["ar4"]]
    ar10 = [[_f(r["speed_fps"]), _f(r["ratio"]), _f(r.get("tank_1")), _f(r.get("tank_2"))]
            for r in m1["ar10"]]
    return ["## M1: wadlin1955 Fig. 15, slope ratio (band 3 % at h/c >= 1)", "",
            _run_line(m1), "",
            *_table(["fps", "Fn_h", "h/c", "model a2/a1 (to 4.09)", "measured", "error",
                     "to 3.09", "read", "band"], rows),
            (f"Worst banded error {100 * m1['worst_error']:.2f} %: "
             f"{'PASS' if m1['pass'] else 'FAIL'}."), "",
            (f"Fn_h = V / sqrt(g h) with the water depth of tank no. 2, h = "
             f"{M1_TANK_DEPTH_FT:g} ft (sqrt(g h) = "
             f"{math.sqrt(G * M1_TANK_DEPTH_FT * FPS) / FPS:.1f} fps). The misses are at 15 fps, "
             f"Fn_h {_depth_froude(15.0):.2f}: near the critical speed of the tank (wadlin1955 "
             "md line 112: below and above it the lift and drag differ; lines 578 to 592: the "
             "transverse waves go with the foil only below it). The model is deep water. Likely "
             "cause, not confirmed: wadlin1955 found no appreciable effect of the critical "
             "speed on the lift-curve slope (md lines 104 and 240, the AR 10 foil in two tanks). "
             "The 2.09 c point at 15 fps has the same pixel as the 4.09 c point (882, 1357): the "
             "symbols merge, so it is not an independent read."), "",
            "Ruling: " + M1_RULING, "",
            "AR 10, slope at 0.84 over slope at 3.84 chords (record):", "",
            *_table(["fps", "model", "tank 1", "tank 2"], ar10)]


def _w4_section(w4: dict[str, Any]) -> list[str]:
    p1, p2 = w4["part_1"], w4["part_2"]
    rows = [[s, _f(p1[s]["steady_lift_n"], 6), _f(p1[s]["march_lift_n"], 6),
             str(p1[s]["steps"]), _f(p1[s]["difference"], 3), _f(p1[s]["tail"], 2)]
            for s in ("image", "wave")]
    iterations = p2["iterations"]
    return ["## W4: the march against the steady solve", "", _run_line(w4), "",
            (f"Part 1 (band): MiniPOC trim with \"wave\", 6 m/s, height "
             f"{p1['trim']['height_m']} m, pitch {_f(p1['trim']['pitch_deg'])} deg, reference "
             "engine."), "",
            *_table(["surface", "steady lift N", "march lift N", "steps", "difference", "tail"],
                    rows),
            (f"Band: image difference + 1e-3 = {_f(p1['band'], 3)}: "
             f"{'PASS' if p1['pass'] else 'FAIL'}."), "",
            ("Part 2 (record): the heave of walree1999 section 5.2 (0.75 c about 1 c, k 0.25), "
             "the lag of one step against the wave part solved again in the step:"), "",
            *_table(["largest difference / lift range", "phase lag deg", "amplitude ratio",
                     "iterations (largest, mean)"],
                    [[_f(p2["largest_difference_over_range"], 3), _f(p2["phase_lag_deg"], 3),
                      _f(p2["amplitude_ratio"], 5),
                      f"{iterations['largest']}, {_f(iterations['mean'], 3)}"]])]


def _w3_section(w3: dict[str, Any]) -> list[str]:
    rows = [[_f(r["chord_froude"]), _f(r["k0_speed_ms"]), _f(r["kj_wave_drag_n"]),
             _f(r["wu_d4_n"]), _f(r["wu_d4_plus_2_d23_n"]), _f(r["kj_over_d4_plus_2_d23"]),
             _f(r["kj_over_d4"]), _f(r["kj_image_over_d2_d3"])] for r in w3["rows"]]
    totals = [[_f(r["chord_froude"]), _f(r["k0_speed_ms"]), _f(r["kj_image_drag_n"]),
               _f(r["kj_wave_drag_n"]), _f(r["code_total_n"]), _f(r["wu_d2_d3_n"]),
               _f(r["wu_d4_n"]), _f(r["wu_total_n"]), _f(r["code_total_over_wu_total"])]
              for r in w3["rows"]]
    st = w3["self_test"]
    return ["## W3: total free-surface drag, Kutta-Joukowski against wu1953 (record, no band)",
            "",
            _run_line(w3), "",
            ("The total free-surface drag (Denis 2026-12-09, stage 5 decisions item 2): the "
             "code's image KJ plus wave KJ drag against D2 + D3 + D4 of wu1953 (eq. (28) plus "
             "eq. (29)), with no re-referencing:"), "",
            *_table(["Fn_c", "k0 speed m/s", "image KJ N", "wave KJ N", "code total N",
                     "D2+D3 N", "D4 N", "D2+D3+D4 N", "code total / wu1953 total"], totals),
            ("Second line, the wave part alone: the wave KJ drag against D4 and against "
             "D4 + 2 (D2+D3), eq. (29) taken about the code's image (the image KJ drag is "
             "-(D2+D3)); see `w3_wave_drag`. KJ / D4 alone does not compare one quantity: the "
             "code's image is about -(D2+D3), not D2+D3."), "",
            *_table(["Fn_c", "k0 speed m/s", "KJ wave drag N", "D4 N", "D4 + 2 (D2+D3) N",
                     "KJ / (D4 + 2 (D2+D3))", "KJ / D4", "image KJ / (D2+D3)"], rows),
            (f"Self-test: elliptic loading, strips / eq. (63) = {_f(st['elliptic_ratio'], 6)}; "
             f"D4 at kappa {st['kappa_small']} / (-2 (D2+D3)) = {_f(st['limit_ratio'], 5)}."),
            "Stated limit: wu1953 is a lifting line (no phase along the chord).", ""]


def _m2_section(m2: dict[str, Any]) -> list[str]:
    rows = [[key, f"{panel['h_m']:g}", f"{panel['speed_ms']:g}", run, _f(r["x_over_bt"], 3),
             _f(r["c_lr"]), _f(r["measured_c_lr"]), _f(r["c_dr"]), _f(r["measured_c_dr"])]
            for key, panel in m2["panels"].items() for run, value in panel["runs"].items()
            for r in value["rows"]]
    return ["## M2: morch1992 tandem, aft foil ratios (record)", "", _run_line(m2), "",
            *_table(["panel", "h m", "U m/s", "forward foil", "x/b", "C_Lr", "measured",
                     "C_Dr", "measured"], rows)]


def _m3_section(m3: dict[str, Any]) -> list[str]:
    cases = ("flap 0 h 457", "flap 0 h 100", "flap 6 h 457", "flap 6 h 100")
    areas = [[_f(r["speed_ms"]), *(f"{_f(r[c]['area_m2'])} / {_f(r[c]['measured_m2'])}"
                                   for c in cases)] for r in m3["rows"]]
    rows = [[_f(r["speed_ms"]),
             *(_f(r[key][which]) for key in ("ratio flap 0", "ratio flap 6",
                                             "flap increment ratio")
               for which in ("model", "measured"))] for r in m3["rows"]]
    flap0 = [r["flap 0 h 457"]["area_m2"] / r["flap 0 h 457"]["measured_m2"] - 1.0
             for r in m3["rows"]]
    inc = [(r["flap 6 h 457"]["area_m2"] - r["flap 0 h 457"]["area_m2"])
           / (r["flap 6 h 457"]["measured_m2"] - r["flap 0 h 457"]["measured_m2"])
           for r in m3["rows"]]
    return ["## M3: day2019 Moth, immersion 100 / 457 mm (record)", "", _run_line(m3), "",
            "Lift area L / (0.5 rho V^2) in m^2, model / measured (day2019 Fig. 9):", "",
            *_table(["U m/s", *(c.replace(" h ", ", h ") + " mm" for c in cases)], areas),
            "Ratios shallow / deep:", "",
            *_table(["U m/s", "ratio flap 0", "measured", "ratio flap 6", "measured",
                     "flap increment ratio", "measured"], rows),
            (f"Before any free-surface effect the model differs from the deep data: the flap-0 "
             f"lift area at 457 mm is {100 * min(flap0):+.0f} to {100 * max(flap0):+.0f} % "
             f"against the data, and the deep flap increment (flap 6 minus flap 0) is "
             f"{min(inc):.2f} to {max(inc):.2f} times the data. So the shallow / deep ratios do "
             "not isolate the free surface. The foil has the section that the paper draws "
             "(Fig. 2, camber 3.2 % at 67 % of the chord). day2019 flags "
             "the zero positions of the incidence and of the flap as uncertain (md line 121), "
             "the flap pointer moving by more than "
             "2 deg under load (md line 123), a vertical raked forward about 7 deg in the boat "
             "with the horizontal mounted to reflect it (md lines 54, 99; the craft file has no "
             "rake), and a possible depth Froude effect at the shallow immersion (md line 171). "
             "A linear lattice gives about one shallow / deep ratio at both flap angles (the "
             "model columns); the data do not. A record: no verdict on the free surface."), ""]


def _m4_section(m4: dict[str, Any]) -> list[str]:
    rows = [[_f(r["alpha_deg"]), _f(r["h_c"]), _f(r["speed_ms"]), _f(r["ratio"]),
             _f(r["measured_ratio"])] for r in m4["rows"]]
    return ["## M4: martinezbarbera2025 kitefoil, shallow / deep C_L (record)", "",
            _run_line(m4), "",
            *_table(["alpha deg", "h_c", "U m/s", "model ratio", "measured ratio"], rows)]


def _s2_section(s2: dict[str, Any]) -> list[str]:
    rows = [[m, str(s2[m]["steps"]), _f(s2[m]["largest"], 3), str(s2[m]["above_band"]),
             str(s2["iterations"])] for m in ("heave", "roll")]
    return ["## S2: Warp solve residual in heave and roll (record, residual line 1e-5)", "",
            _run_line(s2), "",
            *_table(["march", "steps", "largest residual", "steps above 1e-5", "iterations"],
                    rows)]


def _eigen(e: dict[str, Any]) -> str:
    return _f(e["real"], 3) + ("" if not e["imag"] else f" {_f(e['imag'], 3)}i")


def _b1_row(name: str, value: dict[str, Any]) -> list[str]:
    if "roll_pole" not in value:
        return [name, "error: " + value.get("error", "")[:80], "", "", "", ""]
    pole = value["roll_pole"]
    angle = pole["roll_angle_mode"]
    return [name, _f(pole["real"]), _f(pole["imag"]), _f(pole["p_share"], 3),
            f"{_f(angle['real'])} (share {_f(angle['roll_share'], 3)})",
            "; ".join(_eigen(e) for e in pole["spectrum"])]


def _b2_iterates(b: dict[str, Any]) -> list[str]:
    rows = []
    for key, value in b["b2"].items():
        for it in value.get("iterates", []):
            v = it["values"]
            depth = it["foil_depths"]
            flags = [h.split(":")[0][:60] for h in it["health"]
                     if "cuts the surface" in h or "shallower than" in h or "looks like" in h]
            largest = max(abs(it["rows"][r]) / value["data"]["tolerance"][r]
                          for r in it["rows"] if r in value["data"]["tolerance"])
            rows.append([key, str(it.get("iteration")), _f(v.get("pitch")),
                         _f(v.get("rake_port_cmd")), _f(v.get("prop_port_cmd")),
                         _f(depth["front_foil"]["shallowest_m"], 3),
                         _f(depth["elevator_port"]["shallowest_m"], 3),
                         _f(largest, 3), "; ".join(flags) or "-"])
    return _table(["B2 trim that fails", "iterate", "pitch rad", "rake rad", "prop rad/s",
                   "front foil depth m", "elevator depth m", "largest row / tolerance",
                   "health (surface lines)"], rows)


def _b2_check_lines(b: dict[str, Any]) -> list[str]:
    rows = [[key, ("error: " + v["error"][:80]) if "error" in v else "trimmed",
             _f(v.get("values", {}).get("pitch")),
             _f(v["foil_depths"]["front_foil"]["shallowest_m"], 3) if "foil_depths" in v else "-"]
            for key, v in b.get("b2_check", {}).items()]
    low, high = b["b2_speed_range_ms"]
    return [
        *_table(["B2 check (image, 3 m/s, lower height pin)", "result", "pitch rad",
                 "front foil depth m"], rows),
        (f"3 m/s is outside the MiniPOC speed_range_ms ({low:g}, {high:g}). The iterates of the "
         "failed trims (table above, full text and health lines in the json): with the height "
         "pinned at 0.15 m the trim needs a pitch near 0.11 rad, which puts the front foil "
         "within 1.5 to 6.4 cm of the plane (SHALLOW_PART: under 0.25 chord, 2.7 cm). The rows "
         "do not fall below their tolerances, and one Newton step then runs away to a pitch "
         "near 1.05 rad with the front foil out of the water (image), or to 0.25 then 1.18 rad "
         "and a rake of -50.8 rad (wave). With the height pinned at 0.10 or 0.05 m the same "
         "trim converges with the front foil 0.12 or 0.17 m deep. Cause shown by this run: "
         "a Newton run-away into a shallow, then dry, front foil with the height pinned at "
         "0.15 m. The trim code is not changed. The message 'looks like degrees' on a diverged "
         "iterate was misleading; the final fix wave changed it to 'the trim diverged: the "
         "iterate has <key>=<value> rad'."), ""]


def _b3_lines(b: dict[str, Any]) -> list[str]:
    names = sorted({k for v in b["b3"].values()
                    for k in v.get("captive_dfz_dheight_n_per_m_by_part", {})})
    rows = [[n, *(_f(b["b3"][s].get("captive_dfz_dheight_n_per_m_by_part", {}).get(n))
                  for s in ("image", "wave"))] for n in names]
    out = ["Captive dFz / dheight by part (body Fz, N/m; struts in it):", "",
           *_table(["part", "image", "wave"], rows)]
    split = b["b3"].get("wave", {}).get("jacobian_height_split")
    if split:
        captive = b["b3"]["wave"]["captive_total_dfz_dheight_n_per_m"]
        out += [("Column flight.height of the Jacobian (wave), split as `linearize` makes it "
                 "(Fx, Fy, Fz, Mx, My, Mz):"), "",
                *_table(["part of the column", "values"],
                        [[k, ", ".join(_f(x) for x in split[k])]
                         for k in ("column", "held_statics", "terms", "flow")]),
                (f"Like with like: the flow part Fz {_f(split['flow'][2])} N/m against the "
                 f"captive Fz {_f(captive)} N/m ({100 * (split['flow'][2] / captive - 1):+.1f} "
                 "%; settled marches against a straight wake). The held statics (the clipped "
                 f"buoyancy, rho g A_wp of the struts) give {_f(split['held_statics'][2])} N/m, "
                 f"the terms (strut drag at the waterline, pods, propellers) "
                 f"{_f(split['terms'][2])} N/m."), ""]
    return out


def _b_section(b: dict[str, Any]) -> list[str]:
    b2 = [[key, "error: " + value["error"][:80], "-"] if "error" in value else
          [key, ", ".join(f"{k} {_f(v)}" for k, v in value["values"].items()),
           _f(value["thrust_needed_n"])] for key, value in b["b2"].items()]
    b1 = [("MiniPOC " + s, v) for s, v in b["b1"].items()]
    b1 += [("boat " + s, v) for s, v in b.get("b1_boat", {}).items()]
    b3 = [[s, f, _f(d)] for s, v in b["b3"].items()
          for f, d in v.get("dlift_dheight_n_per_m", {}).items()]
    b3 += [[s, "whole craft, captive body Fz (flow)",
            _f(v["captive_total_dfz_dheight_n_per_m"])]
           for s, v in b["b3"].items() if "captive_total_dfz_dheight_n_per_m" in v]
    b3 += [[s, "Jacobian column flight.height (Fx, Fy, Fz, Mx, My, Mz)",
            ", ".join(_f(x) for x in v["jacobian_height_column"])]
           for s, v in b["b3"].items() if "jacobian_height_column" in v]
    return ["## B1 to B3: trims, roll pole, height derivative (record)", "", _run_line(b), "",
            *_table(["B2 trim", "values (rad, m, m/s; prop commands rad/s)",
                     "thrust needed N (nan: the propellers are trimmed)"], b2),
            *_b2_iterates(b), *_b2_check_lines(b),
            *_table(["B1", "roll pole (largest p share) 1/s", "imag rad/s", "p share",
                     "largest roll-angle share: eigenvalue", "spectrum"],
                    [_b1_row(n, v) for n, v in b1]),
            *_table(["B3 surface", "foil or whole craft", "d lift / d height N/m"], b3),
            *_b3_lines(b)]


SECTIONS: tuple[tuple[str, Callable[[dict[str, Any]], list[str]]], ...] = (
    ("s1", _s1_section), ("w2", _w2_section), ("w5", _w5_section), ("m1", _m1_section),
    ("w4", _w4_section), ("w3", _w3_section), ("m2", _m2_section), ("m3", _m3_section),
    ("m4", _m4_section), ("s2", _s2_section), ("b", _b_section))


def page(record: dict[str, Any]) -> str:
    """The page of the record (made from the record file only)."""
    out = ["# Free surface: validation record (stage 5)", "",
           "Made by `scripts/validate_free_surface.py` from `docs/validation/free_surface.json`.",
           "Do not edit: run the script with `--page`. The bands are those of the global",
           "constraints of the stage 5 plan; a band that fails stays as it is.", ""]
    for part, section in SECTIONS:
        if part in record:
            out += section(record[part])
    return "\n".join(out).rstrip() + "\n"


def _plain(value: Any) -> Any:
    """`value` with the numpy scalars and arrays as Python numbers and lists (for JSON)."""
    import numpy as np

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
    parser.add_argument("--store", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--coarse", action="store_true")
    parser.add_argument("--page", action="store_true")
    args = parser.parse_args(argv)
    if args.page:
        PAGE.write_text(page(json.loads(RECORD.read_text())))
        return 0
    if args.coarse and args.out is None:
        parser.error("--coarse writes a test file only: give --out")
    needs_store = {"s1", "w4", "s2", "b"} & set(args.parts)
    if needs_store and args.store is None:
        parser.error(f"parts {sorted(needs_store)} need --store")
    out = RECORD if args.out is None else args.out
    record: dict[str, Any] = json.loads(out.read_text()) if out.exists() else {}
    run = _version()
    makers: dict[str, Callable[[], dict[str, Any]]] = {
        "s1": lambda: s1_step_time(args.store, args.coarse),
        "w2": w2_record,
        "w5": lambda: w5_walree(args.coarse),
        "m1": lambda: m1_wadlin(args.coarse),
        "w4": lambda: w4_march(args.store, args.coarse),
        "w3": lambda: w3_wave_drag(args.coarse),
        "m2": lambda: m2_tandem(args.coarse),
        "m3": lambda: m3_moth(args.coarse),
        "m4": lambda: m4_kitefoil(args.coarse),
        "s2": lambda: s2_residual(args.store, args.coarse),
        "b": lambda: b_trims(args.store, args.coarse),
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
            record[part]["coarse"] = args.coarse
        except Exception:  # noqa: BLE001 - each failed part is named at the end
            traceback.print_exc()
            failed.append(part)
            continue
        print(f"{part}: done in {time.perf_counter() - start:.1f} s", flush=True)
        _write(out, record)
    _write(out, record)
    if args.out is None:
        PAGE.write_text(page(json.loads(RECORD.read_text())))
    if failed:
        print(f"failed parts: {failed}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
