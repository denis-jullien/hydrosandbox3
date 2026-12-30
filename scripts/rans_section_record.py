"""Write the record of the RANS section checks (spec section 6) from the kept results.

    pixi run -e cfd python scripts/rans_section_record.py [--store FOLDER ...]

The script reads `tests/validation/data/rans_section/cases.json` and the kept results
`<key>.json` beside it (`scripts/rans_section_cases.py` writes them). It runs no CFD. It writes:

- `docs/validation/rans_section.md`: the record.
- `tests/validation/data/rans_section/record.json`: each row of the record, with the two XFOIL
  columns and their causes, and the bands B1 to B6.

The two XFOIL columns of each check point (spec section 9):

- (a) the reading of the kept XFOIL table at the RANS `cl`, the Reynolds number and the flap
  angle of the case: `read_branch` on `hinge_branch_of(table)`, the value that the simulator
  uses. The causes of the reading are those of `hydrosandbox.kernels._hinge_read`, made
  here from the public fields of the branch: "outside" (the Reynolds number or the flap angle is
  outside the axis of the table: the end value is read), "lift" (the `cl` is outside the range
  of a cell: the end value of the cell is read), "borrowed" (a cell has no branch of its own),
  "hole" (the `cl` falls between two incidence points of the table that are not neighbours: the
  points between them have no hinge value). "no table": no store keeps the table.
- (b) a new XFOIL run, tripped as the table (`TABLE_N_CRIT`, `TABLE_TRIP`), at the incidence,
  the flap angle and the Reynolds number of the case, on the coordinates of the CFD case
  (`section_points`). Only through `scripts/xfoil_hinge.py`.

The tables are not in the repository. `--store` gives the store folders to search (default:
the POC store, `~/claude-scratch/stores/xfoil/poc`, and the MiniPOC store,
`~/claude-scratch/stores/xfoil/minipoc`). A store folder that does not exist is skipped.
"""

import argparse
import json
import math
import sys
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from hydrosandbox_cfd import SectionCase  # pyright: ignore[reportMissingImports]
from hydrosandbox_cfd.__main__ import part_jobs  # pyright: ignore[reportMissingImports]
from hydrosandbox_cfd.shape import (  # pyright: ignore[reportMissingImports]
    hinge_point,
    section_points,
)

import hydrosandbox as hs
from hydrosandbox.definition.section_table import TABLE_N_CRIT, TABLE_TRIP
from hydrosandbox.errors import InvalidDefinition
from hydrosandbox.solver.drag_tables import node_cell, read_branch
from hydrosandbox.solver.hinge import hinge_branch_of
from hydrosandbox.solver.table_jobs import TableJob, kept_table
from hydrosandbox.store import Store

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the XFOIL runner and the case list
import rans_section_cases as rc
import xfoil_hinge

DOC = rc.ROOT / "docs" / "validation" / "rans_section.md"
DEFAULT_STORES = tuple(Path.home() / "claude-scratch" / "stores" / "xfoil" / name
                       for name in ("poc", "minipoc"))

# Toll (`grumman1965`, tables 3.3.4.2-II and 3.3.4.3-II, the rows of the true contour), the
# values of `tests/solver/test_xfoil_hinge.py`: flap chord -> (incidence slope, flap slope) of
# `ch_f`, per degree.
TOLL = {0.15: (-0.00350, -0.0101), 0.20: (-0.00450, -0.0112), 0.30: (-0.00700, -0.0127),
        0.40: (-0.00950, -0.0140)}

# The bands of the plan (approved by Denis on 2026-12-07). Hard: a miss is reported, not tuned.
B1_FLAP = 0.10
B2_INCIDENCE = 0.15
B3_SPREAD = 0.01
B4_RADIUS = 0.02
B5_HINGE = 1e-3
B6_MIRROR = 1e-5

# Ruling R14: three runs of one key before ruling R13 (maker 1), measured on 2026-12-07 (the
# ledger of the plan, "Controller probe" and "Controller probe 2"). The case is the coarse NACA
# case of the grid study: NACA 0009, hinge 0.80, incidence 2, flap 0, Re 1.43e6, f 1.41421356.
START_STATE = {
    "case": {"airfoil": "naca0009", "hinge": 0.8, "alpha_deg": 2.0, "flap_deg": 0.0,
             "re": 1.43e6, "f": 1.41421356, "radius_c": 30.0},
    "maker": 1,
    "runs": [
        {"run": "run 1 (probe)", "steady_stop_it": 4260, "urans_ch_f": -0.0094344,
         "mean_ch_f_1_to_2": -0.0094304},
        {"run": "run 3", "steady_stop_it": 4229, "urans_ch_f": -0.0093158,
         "mean_ch_f_1_to_2": -0.0093006},
        {"run": "proof run", "steady_stop_it": 4179, "urans_ch_f": -0.0093368,
         "mean_ch_f_1_to_2": None},
    ],
    "gap_ch_f": {"t_0.3_to_0.4": 1.10e-4, "t_1.9_to_2.0": 1.30e-4},
    "gap_cl": {"t_0.3_to_0.4": 8e-5, "t_1.9_to_2.0": 1.3e-4},
    "after_r13": {"steady_stop_it": 4000, "urans_t_end": 0.26,
                  "ch_f": -0.009431944559866005, "cl": 0.21816469785837325,
                  "polls_s": [5.0, 20.0]},
    "folders": ["~/claude-scratch/2026-12-07/urans-probe/",
                "~/claude-scratch/2026-12-07/urans-long/",
                "~/claude-scratch/2026-12-07/urans-rerun/"],
}
"""The values are measured. The gaps are between run 1 and run 3 (window means, c/U). The
means over 1 to 2 c/U are of the two runs continued to 2.0 c/U. `after_r13`: two fresh runs
with a poll of 5 s and of 20 s gave these values, equal to the last digit."""


def home_text(path: Path) -> str:
    """`path` from the home folder (`~/...`) when it is in it: no path of this machine goes in
    the record."""
    try:
        return "~/" + path.resolve().relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        return str(path)


# ---------------------------------------------------------------- reading the kept data


def load(data: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """`cases.json` and the kept result of each of its keys (a missing file or a file with
    another key is not kept)."""
    cases = json.loads((data / rc.CASES_FILE).read_text())
    kept = {}
    for entry in cases["cases"]:
        path = data / f"{entry['key']}.json"
        if path.is_file():
            result = json.loads(path.read_text())
            if result.get("key") == entry["key"]:
                kept[entry["key"]] = result
    return cases, kept


def case_objects(cases: dict[str, Any]) -> dict[str, SectionCase]:
    """The `SectionCase` of each key of `cases.json`, made again from the case list with the
    maker and OpenFOAM versions of the file (so the record needs no OpenFOAM)."""
    found = {case.key_of(maker=cases["maker"], openfoam=cases["openfoam"]): case
             for case in rc.RECORD_CASES}
    missing = [e["key"] for e in cases["cases"] if e["key"] not in found]
    if missing:
        raise SystemExit(f"{rc.CASES_FILE} has keys that the case list does not make "
                         f"({', '.join(missing)}): run scripts/rans_section_cases.py --list")
    return found


def _sha(airfoil: hs.Airfoil) -> str:
    return SectionCase(airfoil, hinge=0.5, flap_deg=0.0, alpha_deg=0.0, re=1e6).as_dict()[
        "airfoil_sha256"]


def owner_tables(stores: Sequence[Path]) -> dict[str, dict[str, Any]]:
    """For each owner section (by the SHA-256 of its points): its table job, the kept table (or
    None) and the state of the table."""
    out = {}
    for craft_file in (rc.POC_FILE, rc.MINIPOC_FILE):
        (job,) = part_jobs(craft_file, rc.PART)
        table, state, where = None, "no table", None
        for folder in stores:
            if not folder.is_dir():
                continue
            try:
                table = kept_table(Store(folder), job)
            except InvalidDefinition as exc:
                state = f"table refused: {exc}"
                continue
            if table is not None:
                state, where = "kept", home_text(folder)
                break
        out[_sha(job.airfoil)] = {"job": job, "table": table, "state": state, "store": where}
    return out


# ---------------------------------------------------------------- the two XFOIL columns


def table_reading(table: hs.SectionTable, job: TableJob, cl: float, re: float,
                  flap_deg: float) -> dict[str, Any]:
    """Column (a): `ch_f` read from the table at the RANS `cl`, `re` and `flap_deg`, with the
    causes of the reading (module docstring) and the ends of the two axes."""
    assert job.hinge_x_over_c is not None
    branch = hinge_branch_of(table)
    log_re, flap = math.log10(re), math.radians(flap_deg)
    value, _, _ = read_branch(
        np.array([cl]), np.array([log_re]), np.array([flap]), branch.log_re0, branch.dlog_re,
        branch.n_re, branch.flap0, branch.dflap, branch.n_flap, branch.cl_low, branch.cl_high,
        branch.ch)
    re_end = branch.log_re0 + branch.dlog_re * (branch.n_re - 1)
    flap_end = branch.flap0 + branch.dflap * (branch.n_flap - 1)
    outside = []
    if log_re < branch.log_re0 or log_re > re_end:
        outside.append("reynolds")
    if flap < branch.flap0 or flap > flap_end:
        outside.append("flap")
    # The cells with a weight above zero: the rule of `read_branch` (`kernels._hinge_read`).
    x = float(np.clip((flap - branch.flap0) / branch.dflap, 0.0, branch.n_flap - 1))
    y = float(np.clip((log_re - branch.log_re0) / branch.dlog_re, 0.0, branch.n_re - 1))
    if branch.n_flap == 1:
        x = 0.0
    f0, f1, wf = node_cell(np.array([x]), branch.n_flap)
    r0, r1, wr = node_cell(np.array([y]), branch.n_re)
    cells = [(int(f[0]), int(r[0])) for f, w_f in ((f0, 1.0 - wf[0]), (f1, wf[0]))
             for r, w_r in ((r0, 1.0 - wr[0]), (r1, wr[0])) if w_f * w_r > 0.0]
    lift = any(cl < branch.cl_low[c] or cl > branch.cl_high[c] for c in cells)
    borrowed = any(bool(branch.borrowed[c]) for c in cells)
    hole = any(_bridges_a_hole(table, c, cl) for c in cells if not branch.borrowed[c])
    causes = (["outside"] if outside else []) + (["lift"] if lift else []) + (
        ["borrowed"] if borrowed else []) + (["hole"] if hole else [])
    flap_ratio = 1.0 - job.hinge_x_over_c
    return {
        "ch": float(value[0]), "ch_f": float(value[0]) / flap_ratio**2, "at_cl": cl,
        "causes": causes, "outside": outside,
        "re_axis": [10.0**branch.log_re0, 10.0**re_end],
        "flap_axis_deg": [math.degrees(branch.flap0), math.degrees(flap_end)],
    }


def _bridges_a_hole(table: hs.SectionTable, cell: tuple[int, int], cl: float) -> bool:
    """True when `cl` falls between two points of the sweep of `cell` that have a hinge value
    but are not neighbours on the incidence axis (`hinge_branch_of` keeps the points with a
    value and joins them with a line)."""
    assert table.ch is not None and table.ch_cl is not None
    ch, ch_cl = table.ch[cell], table.ch_cl[cell]
    index = np.flatnonzero(np.isfinite(ch) & np.isfinite(ch_cl))
    if index.size < 2:
        return False
    lift = ch_cl[index]
    first, last = int(np.argmin(lift)), int(np.argmax(lift))
    if first >= last:
        return False
    part = np.maximum.accumulate(lift[first:last + 1])
    where = index[first:last + 1]
    j = int(np.searchsorted(part, cl))
    if j <= 0 or j >= part.size:
        return False  # outside the cell: the cause "lift"
    return bool(where[j] - where[j - 1] > 1)


def xfoil_point(case: SectionCase) -> dict[str, Any]:
    """Column (b): one tripped XFOIL run at the incidence, flap angle and Reynolds number of
    `case`, on the coordinates of the CFD case."""
    points = section_points(case.airfoil, case.hinge, math.radians(case.flap_deg))
    sweep = xfoil_hinge.hinge_sweep(points, hinge_point(case.airfoil, case.hinge),
                                    np.array([case.alpha_deg]), case.re, TABLE_N_CRIT, TABLE_TRIP)
    ch, cl = float(sweep.ch[0]), float(sweep.cl[0])
    ok = math.isfinite(ch)
    return {"ch": ch if ok else None, "ch_f": ch / (1.0 - case.hinge)**2 if ok else None,
            "cl": cl if math.isfinite(cl) else None, "causes": [] if ok else ["hole"],
            "killed": sweep.killed, "version": sweep.version}


# ---------------------------------------------------------------- rows, slopes and bands


def make_rows(cases: dict[str, Any], kept: dict[str, dict[str, Any]],
              objects: dict[str, SectionCase], tables: dict[str, dict[str, Any]],
              failed: dict[str, str], xfoil: bool = True) -> list[dict[str, Any]]:
    """One row for each case of `cases.json`, in its order. `failed`: the cases whose runner
    stopped with an error (`failed.json`)."""
    rows = []
    done: dict[tuple, dict[str, Any]] = {}
    for entry in cases["cases"]:
        key, values = entry["key"], entry["case"]
        case = objects[key]
        result = kept.get(key)
        row: dict[str, Any] = {"key": key, "groups": entry["groups"], "case": values,
                               "kept": result is not None, "failed": failed.get(key)}
        if result is not None:
            steady, urans = result["steady"], result.get("urans")
            row.update({
                "class": steady["class"],
                "value": result["value"],
                "steady": {k: steady.get(k) for k in ("stop", "means", "half_amplitudes",
                                                       "iterations", "residual_drops")},
                "urans": None if urans is None else {
                    k: urans.get(k) for k in ("stop", "value", "ptp", "period", "t_end",
                                              "limit", "steps")},
                "flags": list(result["health"].get("flags", [])),
                "wall": result["health"].get("wall", {}),
                "ch_error": result["health"].get("wall", {}).get("ch_error"),
                "cost": {"wall_s": result.get("wall_s"),
                         "cells": result.get("mesh", {}).get("n_cells"),
                         "iterations": steady.get("iterations"),
                         "urans_steps": None if urans is None else urans.get("steps"),
                         "urans_t_end": None if urans is None else urans.get("t_end")},
            })
        owner = tables.get(values["airfoil_sha256"])
        if owner is None:
            row["table"] = {"state": "no table (no table of this section in the craft files)",
                            "causes": ["no table"]}
        elif owner["table"] is None:
            row["table"] = {"state": owner["state"], "key": owner["job"].key,
                            "causes": ["no table"]}
        elif result is None or result["value"] is None:
            row["table"] = {"state": "kept", "key": owner["job"].key, "store": owner["store"],
                            "causes": ["no RANS cl"]}
        else:
            reading = table_reading(owner["table"], owner["job"], result["value"]["cl"],
                                    values["re"], values["flap_deg"])
            row["table"] = {"state": "kept", "key": owner["job"].key, "store": owner["store"],
                            **reading}
        if xfoil:
            point = (values["airfoil_sha256"], values["hinge"], values["flap_deg"],
                     values["alpha_deg"], values["re"])
            if point not in done:
                done[point] = xfoil_point(case)
            row["xfoil"] = done[point]
        rows.append(row)
    return rows


def find(rows: Iterable[dict[str, Any]], **want: Any) -> dict[str, Any] | None:
    """The row whose case has the values `want` (`airfoil`, `hinge`, `alpha_deg`, ...); the
    defaults are `f` 1 and `radius_c` 30."""
    want = {"f": 1.0, "radius_c": 30.0, **want}
    for row in rows:
        if all(math.isclose(row["case"][k], v, rel_tol=1e-9, abs_tol=1e-12)
               if isinstance(v, float) else row["case"][k] == v for k, v in want.items()):
            return row
    return None


def _value(row: dict[str, Any] | None, name: str) -> float | None:
    if row is None or not row["kept"] or row["value"] is None:
        return None
    return float(row["value"][name])


def _why(rows: Sequence[dict[str, Any] | None]) -> str:
    """Why a value is missing among `rows`: "not run", or "no value" (a case that is not
    settled or that failed)."""
    if any(r is None or (not r["kept"] and not r.get("failed")) for r in rows):
        return "not run"
    return "no value"


def slopes(rows: Sequence[dict[str, Any]], airfoil: str, hinge: float, re: float,
           column: str = "rans") -> dict[str, Any]:
    """The central differences of the 5 points of `hinge_points` (per degree), from the RANS
    values (`column` "rans"), the table readings ("table") or the XFOIL run ("xfoil")."""
    pts = {(a, d): find(rows, airfoil=airfoil, hinge=hinge, re=re, alpha_deg=a, flap_deg=d)
           for a, d in ((-2.0, 0.0), (0.0, 0.0), (2.0, 0.0), (0.0, -2.0), (0.0, 2.0))}

    def get(a: float, d: float, name: str) -> float | None:
        row = pts[(a, d)]
        if column == "rans":
            return _value(row, name)
        cell = None if row is None else row.get(column)
        if cell is None or cell.get(name) is None:
            return None
        return float(cell[name])

    out: dict[str, Any] = {}
    for name in ("ch_f", "cl"):
        lo_a, hi_a = get(-2.0, 0.0, name), get(2.0, 0.0, name)
        lo_d, hi_d = get(0.0, -2.0, name), get(0.0, 2.0, name)
        out[f"d{name}_dalpha"] = None if lo_a is None or hi_a is None else (hi_a - lo_a) / 4.0
        out[f"d{name}_ddelta"] = None if lo_d is None or hi_d is None else (hi_d - lo_d) / 4.0
    out["ch_f0"] = get(0.0, 0.0, "ch_f")
    if column == "rans" and None in out.values():
        out["missing"] = _why(list(pts.values()))
    if column == "table":
        out["causes"] = sorted({c for r in pts.values() if r is not None
                                for c in (r.get("table") or {}).get("causes", [])})
    return out


def _band(status_items: list[dict[str, Any]]) -> dict[str, Any]:
    states = {item["status"] for item in status_items}
    status = ("miss" if "miss" in states else "no value" if "no value" in states
              else "not run" if "not run" in states else "pass")
    return {"status": status, "items": status_items}


def hinge_check(row: dict[str, Any]) -> dict[str, float | None]:
    """The numbers of the B5 check of a row: `ch_own` (the second integration), `ch_forces`
    (the `forces` value at the same time), their absolute difference, and the relative error
    `ch_error = abs(ch_own - ch_forces) / max(abs(ch_forces), 1e-12)` of `run.py` (the band
    value). All None when the row has no kept result or the wall check has no such number."""
    wall = row.get("wall") or {}
    own, forces = wall.get("ch_own"), wall.get("ch_forces")
    return {"ch_own": own, "ch_forces": forces,
            "abs_difference": None if own is None or forces is None else abs(own - forces),
            "relative_error": row.get("ch_error") if row["kept"] else None}


def b5_text(item: dict[str, Any]) -> str:
    """`ch_own`, `ch_forces`, the absolute difference and the relative error of a B5 item."""
    return (f"own {fmt(item.get('ch_own'), 6)}, forces {fmt(item.get('ch_forces'), 6)}, "
            f"abs {fmt(item.get('abs_difference'), 2)}, rel {pct(item.get('relative_error'))}")


def _item(name: str, value: float | None, limit: float, why: str = "") -> dict[str, Any]:
    if value is None:
        return {"name": name, "value": None, "limit": limit,
                "status": "not run" if why == "not run" else "no value"}
    return {"name": name, "value": value, "limit": limit,
            "status": "pass" if value <= limit else "miss"}


def bands(rows: Sequence[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The bands B1 to B6 of the plan on the rows."""
    naca = "naca0009"
    b1, b2, b6 = [], [], []
    for hinge in rc.TOLL_HINGES:
        ratio = round(1.0 - hinge, 2)
        s = slopes(rows, naca, hinge, rc.RE_TOLL)
        toll_a, toll_d = TOLL[ratio]
        why = s.get("missing", "")
        d = None if s["dch_f_ddelta"] is None else abs(s["dch_f_ddelta"] / toll_d - 1.0)
        a = None if s["dch_f_dalpha"] is None else abs(s["dch_f_dalpha"] / toll_a - 1.0)
        b1.append(_item(f"flap chord {ratio:.2f}: abs(flap slope / Toll - 1)", d, B1_FLAP, why))
        b2.append(_item(f"flap chord {ratio:.2f}: abs(incidence slope / Toll - 1)", a,
                        B2_INCIDENCE, why))
        for (a1, d1), (a2, d2), word in (((2.0, 0.0), (-2.0, 0.0), "incidence +-2"),
                                         ((0.0, 2.0), (0.0, -2.0), "flap +-2")):
            r1 = find(rows, airfoil=naca, hinge=hinge, re=rc.RE_TOLL, alpha_deg=a1, flap_deg=d1)
            r2 = find(rows, airfoil=naca, hinge=hinge, re=rc.RE_TOLL, alpha_deg=a2, flap_deg=d2)
            for name in ("cl", "ch_f"):
                v1, v2 = _value(r1, name), _value(r2, name)
                total = None if v1 is None or v2 is None else abs(v1 + v2)
                b6.append(_item(f"flap chord {ratio:.2f}, {word}: abs({name}(+) + {name}(-))",
                                total, B6_MIRROR, _why([r1, r2])))
    grid = [find(rows, airfoil=naca, hinge=rc.HINGE_TOLL, re=rc.RE_TOLL, alpha_deg=2.0,
                 flap_deg=0.0, f=f) for f in rc.GRIDS[1:]]
    b3 = [_item("ch_f of f = 1, 0.71, 0.5: (max - min) / abs(medium)",
                spread([_value(r, "ch_f") for r in grid], 0), B3_SPREAD,
                _why(grid))]
    b4 = []
    for a, d, word in ((2.0, 0.0, "incidence slope"), (0.0, 2.0, "flap slope")):
        near = find(rows, airfoil=naca, hinge=rc.HINGE_TOLL, re=rc.RE_TOLL, alpha_deg=a,
                    flap_deg=d)
        far = find(rows, airfoil=naca, hinge=rc.HINGE_TOLL, re=rc.RE_TOLL, alpha_deg=a,
                   flap_deg=d, radius_c=rc.RADIUS_FAR)
        v30, v60 = _value(near, "ch_f"), _value(far, "ch_f")
        change = None if v30 is None or v60 is None else abs(v60 / v30 - 1.0)
        b4.append(_item(f"{word} (ch_f at {word.split()[0]} 2): abs(60 c / 30 c - 1)", change,
                        B4_RADIUS, _why([near, far])))
    b5 = []
    for row in rows:
        c = row["case"]
        name = (f"{c['airfoil']} hinge {c['hinge']:g} incidence {c['alpha_deg']:g} flap "
                f"{c['flap_deg']:g} Re {c['re']:.3g} f {c['f']:.3g} R {c['radius_c']:g}")
        error = row.get("ch_error") if row["kept"] else None
        b5.append({**_item(name, error, B5_HINGE,
                           "" if row["kept"] or row.get("failed") else "not run"),
                   **hinge_check(row)})
    return {"B1": _band(b1), "B2": _band(b2), "B3": _band(b3), "B4": _band(b4),
            "B5": _band(b5), "B6": _band(b6)}


def start_state(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """The block of ruling R14: the measured runs of `START_STATE`, the spread of the two long
    runs (computed from the measured means), and the value of the same case in this record."""
    means = [r["mean_ch_f_1_to_2"] for r in START_STATE["runs"]
             if r["mean_ch_f_1_to_2"] is not None]
    row = find(rows, **START_STATE["case"])
    return {**START_STATE,
            "spread_ch_f_1_to_2": (max(means) - min(means)) / min(abs(m) for m in means),
            "this_record": None if row is None or not row["kept"] else {
                "key": row["key"], "ch_f": _value(row, "ch_f"), "cl": _value(row, "cl")}}


def spread(values: Sequence[float | None], medium: int) -> float | None:
    """(largest - smallest) / abs(values[medium]), or None when a value is missing."""
    known = [v for v in values if v is not None]
    if len(known) != len(values):
        return None
    return (max(known) - min(known)) / abs(known[medium])


def richardson(f_values: Sequence[float], values: Sequence[float | None]) -> dict[str, Any]:
    """The observed order and the Richardson value from three grids of one ratio (coarse to
    fine). "no order" when the three values are not monotone."""
    known = [v for v in values if v is not None]
    if len(known) != 3:
        return {"order": None, "value": None, "note": "Not all three grids have a value."}
    v1, v2, v3 = known
    r = f_values[0] / f_values[1]
    d1, d2 = v1 - v2, v2 - v3
    if d1 == 0.0 or d2 == 0.0 or (d1 > 0.0) != (d2 > 0.0):
        return {"order": None, "value": None, "note": "No order: the values are not monotone."}
    p = math.log(d1 / d2) / math.log(r)
    return {"order": p, "value": v3 + (v3 - v2) / (r**p - 1.0), "note": ""}


# ---------------------------------------------------------------- the document


def fmt(x: float | None, digits: int = 5) -> str:
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "-"
    return f"{x:.{digits}g}"


def pct(x: float | None) -> str:
    return "-" if x is None else f"{100.0 * x:.2f} %"


def ratio(a: float | None, b: float | None) -> str:
    return "-" if a is None or b is None or b == 0.0 else f"{a / b:.3f}"


def case_text(c: dict[str, Any]) -> str:
    return (f"{c['airfoil']}, hinge {c['hinge']:g}, incidence {c['alpha_deg']:g}, flap "
            f"{c['flap_deg']:g}, Re {c['re']:.3g}, f {c['f']:.3g}, R {c['radius_c']:g} c")


def table_text(cell: dict[str, Any] | None) -> str:
    if not cell:
        return "-"
    value = fmt(cell.get("ch_f")) if cell.get("ch_f") is not None else ""
    causes = [c if c != "outside" else f"outside ({', '.join(cell.get('outside', []))})"
              for c in cell.get("causes", [])]
    return " ".join(p for p in (value, f"({'; '.join(causes)})" if causes else "") if p) or "-"


def flags_text(row: dict[str, Any]) -> str:
    flags = [f for f in row.get("flags", []) if f != "cd not verified"]
    return "; ".join(flags) if flags else "none"


def class_text(row: dict[str, Any] | None) -> str:
    if row is None:
        return "not run"
    if not row["kept"]:
        return "failed" if row.get("failed") else "not run"
    return row["class"]


def start_state_text(w: Callable[[str], None], record: dict[str, Any]) -> None:
    """The text of ruling R14 in section 1: the measured runs and what they mean for B3, B4 and
    B6."""
    st, rows, band = record["start_state"], record["rows"], record["bands"]
    gap_ch, gap_cl, r13, now = st["gap_ch_f"], st["gap_cl"], st["after_r13"], st["this_record"]
    w("### The URANS level and its start state (ruling R14)")
    w("")
    w(f"Before ruling R13 (maker {st['maker']}), one key ran three times: NACA 0009, hinge "
      f"{st['case']['hinge']:g}, incidence {st['case']['alpha_deg']:g}, flap "
      f"{st['case']['flap_deg']:g}, f {st['case']['f']:.9g} (the coarse grid). The steady "
      "stop then came from the wall-time poll, so each URANS run started from another steady "
      "state. All values below are measured (folders: "
      + ", ".join(f"`{f}`" for f in st["folders"]) + ").")
    w("")
    w("| Run | Steady stop, iterations | URANS `ch_f` (settled) | Mean `ch_f`, 1 to 2 c/U |")
    w("|---|---|---|---|")
    for r in st["runs"]:
        w(f"| {r['run']} | {r['steady_stop_it']} | {fmt(r['urans_ch_f'], 5)} | "
          f"{fmt(r['mean_ch_f_1_to_2'], 5)} |")
    w("")
    w(f"The gap between run 1 and run 3 does not close up to 2.0 c/U: `ch_f` "
      f"{fmt(gap_ch['t_0.3_to_0.4'], 3)} at 0.3 to 0.4 c/U and {fmt(gap_ch['t_1.9_to_2.0'], 3)} "
      f"at 1.9 to 2.0 c/U; `cl` {fmt(gap_cl['t_0.3_to_0.4'], 2)} and "
      f"{fmt(gap_cl['t_1.9_to_2.0'], 2)}. The spread of the two means over 1 to 2 c/U is "
      f"{pct(st['spread_ch_f_1_to_2'])} in `ch_f` (computed from the measured means); the `cl` "
      "gap is about 0.06 % of `cl`. This record gives no cause for the two levels.")
    w("")
    this = ("" if now is None else
            f" The run of this record (key `{now['key']}`) gives `ch_f` {now['ch_f']!r} and "
            f"`cl` {now['cl']!r}.")
    w(f"Ruling R13 (maker 2) judges each stop at fixed checkpoints, so the stop is now a "
      f"function of the case only. Measured: two fresh runs of the same case with a poll of "
      f"{r13['polls_s'][0]:g} s and {r13['polls_s'][1]:g} s gave a steady stop at "
      f"{r13['steady_stop_it']} iterations, a URANS end at {r13['urans_t_end']:g} c/U and "
      f"`ch_f` {r13['ch_f']!r}, equal to the last digit.{this} But R13 does not remove the "
      "dependence of the URANS level on the start state: it fixes one start state for each "
      "key.")
    w("")
    naca = [r for r in rows if r["case"]["airfoil"] == "naca0009" and r["kept"]]
    shed = [r for r in naca if r["urans"] is not None]
    grid = [find(rows, airfoil="naca0009", hinge=rc.HINGE_TOLL, re=rc.RE_TOLL, alpha_deg=2.0,
                 flap_deg=0.0, f=f) for f in rc.GRIDS[1:]]
    b6 = {name: max((i["value"] for i in band["B6"]["items"]
                     if i["value"] is not None and f"abs({name}(+)" in i["name"]), default=None)
          for name in ("cl", "ch_f")}
    w("So:")
    w("")
    b3 = band["B3"]["items"][0]["value"]
    above = ("" if b3 is None else " above" if b3 > st["spread_ch_f_1_to_2"] else " inside")
    w(f"- B3 (1 %) and B4 (2 %) cannot be judged below that spread on the NACA cases that shed "
      f"(settled by URANS: {len(shed)} of the {len(naca)} kept NACA cases of this record). B3 "
      f"measured {pct(b3)},{above} the spread of {pct(st['spread_ch_f_1_to_2'])} (measured on "
      f"the f {st['case']['f']:.9g} case). The B3 cases are of the classes "
      f"{', '.join(class_text(r) for r in grid)} (f = 1, 0.71, 0.5): a steady converged case "
      "has no URANS level. This record gives no cause for the B3 miss.")
    w(f"- The B6 values sit inside that spread: the largest B6 value is {fmt(b6['cl'], 2)} in "
      f"`cl` and {fmt(b6['ch_f'], 2)} in `ch_f` (absolute), against the measured gaps of "
      f"{fmt(gap_cl['t_0.3_to_0.4'], 2)} to {fmt(gap_cl['t_1.9_to_2.0'], 2)} in `cl` and "
      f"{fmt(gap_ch['t_0.3_to_0.4'], 3)} to {fmt(gap_ch['t_1.9_to_2.0'], 3)} in `ch_f`. The "
      "spread is measured on one case only (f 1.41421356); the B6 pairs are at f = 1. A B6 "
      "pass would not show that each case sits on the right level.")
    w("- The B5 misses are cases with `ch` near 0, where the relative error has a small "
      "denominator (the absolute differences are in the B5 table above).")
    w("- The bands stay as approved.")
    w("")


def document(record: dict[str, Any]) -> str:
    rows, band = record["rows"], record["bands"]
    n_kept = sum(r["kept"] for r in rows)
    out: list[str] = []
    w = out.append
    w("# The RANS check points of the flap hinge moment: the record")
    w("")
    w("This record is made by `scripts/rans_section_record.py` from the kept results in "
      "`tests/validation/data/rans_section/`. Do not edit it by hand. The design is "
      "`docs/superpowers/specs/2026-12-06-section-cfd-check-points-design.md` (section 6); the "
      "bands B1 to B6 are those of the plan, approved by Denis on 2026-12-07. A band is hard: a "
      "miss is reported here and to the owner. It is never tuned.")
    w("")
    w(f"**State: {n_kept} of {len(rows)} cases have a kept result.** "
      f"Maker version {record['maker']}, {record['openfoam']}.")
    failed = [r for r in rows if r.get("failed")]
    if n_kept < len(rows):
        w("The cases with no kept result show \"not run\". A band that needs them is not "
          "evaluated (\"not run\"). Run `scripts/rans_section_cases.py` for the missing cases.")
    if failed:
        w("")
        w(f"**{len(failed)} cases failed** (the runner stopped with an error; no value):")
        w("")
        for r in failed:
            w(f"- {case_text(r['case'])}: {r['failed']}")
    w("")
    w("Read this first:")
    w("")
    w("- The values are 2-D RANS (`simpleFoam`, k-omega SST, fully turbulent). A case that "
      "does not converge goes on with URANS (`pimpleFoam`); its value is the time mean of the "
      "last window of 0.1 c/U (spec 5.4). The steady cycle mean and its half amplitude are "
      "always beside it.")
    w("- Each stop is judged at fixed checkpoints (steady: every 100 iterations; URANS: every "
      "0.01 c/U), so the stop is a function of the case only (ruling R13, maker 2). But on the "
      "one case measured (NACA 0009, hinge 0.8, incidence 2, f 1.41421356), the URANS level "
      "changed with its start state by about 1.4 % in `ch_f` (measured before R13; section 1, "
      "\"The URANS level and its start state\"). The other cases that shed were not measured.")
    w("- The y+ check and the side labels of `views/wall.json` take a wall face as base when "
      "abs(n_x) > 0.9 (`post.py`). This rule also takes faces at the nose. Measured on the test "
      "data `cfd/tests/data/n0_a2_f1`: 36 faces are base, 10 of them at the nose (x from 1e-5 "
      "to 7.4e-4 c). So the y+ mean and the y+ maximum away from the base skip the nose, the "
      "base y+ maximum holds nose values, and `wall.json` labels the nose \"base\" with no cf. "
      "On that case the nose y+ maximum is 1.587 and the reported maximum away is 1.495 (both "
      "below 2). `ch`, `ch_own` and band B5 do not use these faces (they use x > hinge). The "
      "fix changes the content of a result: it waits for the next maker version (spec, section "
      "5.4, \"The next maker version\").")
    w("- RANS includes the wall shear in `ch`. XFOIL `FMOM` uses the pressure only.")
    w("- `ch` is positive toward a positive flap angle (trailing edge down), by "
      "`1/2 rho U^2 c^2`; `ch_f = ch / (1 - hinge)^2`. The slopes are per degree.")
    w("- `cd` is not verified in this slice (every case has the flag \"cd not verified\"; the "
      "tables below do not repeat it).")
    w("- XFOIL (a): the kept table read at the RANS `cl` (the value of the simulator), with its "
      "causes. XFOIL (b): a new tripped XFOIL run at the incidence, flap angle and Reynolds "
      "number of the case, on the coordinates of the CFD case. Causes: \"outside\" (Reynolds "
      "number or flap angle outside the table axis: the end value is read), \"lift\" (the `cl` "
      "is outside a cell: the end value of the cell), \"borrowed\" (a cell with no branch of "
      "its own), \"hole\" (the reading joins two incidence points across points with no hinge "
      "value; for (b): XFOIL did not converge), \"no table\" (no store keeps the table).")
    w("")

    w("## The bands")
    w("")
    w("| Band | Check | Limit | Status | Worst value |")
    w("|---|---|---|---|---|")
    names = {"B1": "NACA 0009, flap slope of `ch_f` against Toll",
             "B2": "NACA 0009, incidence slope of `ch_f` against Toll",
             "B3": "NACA 0009 0.20, incidence 2: spread of `ch_f`, f = 1, 0.71, 0.5",
             "B4": "NACA 0009 0.20: radius 60 c against 30 c",
             "B5": "every case: second hinge moment against `forces`",
             "B6": "NACA 0009 mirror pairs, `cl` and `ch_f`"}
    limits = {"B1": "10 %", "B2": "15 %", "B3": "1 %", "B4": "2 %", "B5": "0.1 %",
              "B6": "1e-5 absolute"}
    for b in ("B1", "B2", "B3", "B4", "B5", "B6"):
        values = [i["value"] for i in band[b]["items"] if i["value"] is not None]
        worst = max(values) if values else None
        shown = fmt(worst, 3) if b == "B6" else pct(worst)
        w(f"| {b} | {names[b]} | {limits[b]} | {band[b]['status']} | {shown} |")
    misses = [(b, i) for b in band for i in band[b]["items"] if i["status"] == "miss"]
    w("")
    if misses:
        w("The misses (reported, not tuned). Each missed check is a strict expected failure in "
          "`tests/validation/test_rans_section.py` (`REPORTED_MISSES`, ruling R16): the tier "
          "fails when one of them starts to pass, or when a check that is not in the list "
          "misses.")
        w("")
        for b, i in misses:
            shown = fmt(i["value"], 3) if b == "B6" else pct(i["value"])
            extra = f" ({b5_text(i)})" if b == "B5" else ""
            w(f"- {b}: {i['name']}: {shown} (limit "
              f"{fmt(i['limit'], 3) if b == 'B6' else pct(i['limit'])}){extra}")
        w("")
    no_value = [(b, i) for b in band for i in band[b]["items"] if i["status"] == "no value"]
    if no_value:
        w("No value (a case did not settle, or has no second hinge moment): "
          + "; ".join(f"{b} {i['name']}" for b, i in no_value) + ".")
        w("")
    w("Band B5 for each case. The band value is the relative error `abs(own - forces) / "
      "max(abs(forces), 1e-12)` (`run.py`). Where `ch` is near 0, the small denominator makes "
      "the relative error large; the absolute difference is beside it. The band is not "
      "changed.")
    b5_miss = [i for i in band["B5"]["items"] if i["status"] == "miss"]
    if b5_miss:
        forces = max(abs(i["ch_forces"]) for i in b5_miss)
        diffs = [i["abs_difference"] for i in b5_miss]
        w(f"The {len(b5_miss)} misses of B5 are cases with `ch` near 0 (measured: "
          f"abs(`ch_forces`) at most {fmt(forces, 3)}; absolute differences {fmt(min(diffs), 2)}"
          f" to {fmt(max(diffs), 2)}).")
    w("")
    w("| Case | `ch_own` | `ch_forces` | Absolute difference | Relative error | Status |")
    w("|---|---|---|---|---|---|")
    for i in band["B5"]["items"]:
        w(f"| {i['name']} | {fmt(i.get('ch_own'), 6)} | {fmt(i.get('ch_forces'), 6)} | "
          f"{fmt(i.get('abs_difference'), 2)} | {pct(i.get('relative_error'))} | "
          f"{i['status']} |")
    w("")

    w("## 1. Verification: NACA 0009, hinge 0.80, incidence 2 deg, Re 1.43e6")
    w("")
    w("| f | Cells | Class | `cl` | `ch_f` | `cd` |")
    w("|---|---|---|---|---|---|")
    grid_rows = [find(rows, airfoil="naca0009", hinge=rc.HINGE_TOLL, re=rc.RE_TOLL,
                      alpha_deg=2.0, flap_deg=0.0, f=f) for f in rc.GRIDS]
    for f, row in zip(rc.GRIDS, grid_rows, strict=True):
        cells = None if row is None or not row["kept"] else row["cost"]["cells"]
        w(f"| {f:.4g} | {cells if cells is not None else '-'} | {class_text(row)} | "
          f"{fmt(_value(row, 'cl'), 6)} | {fmt(_value(row, 'ch_f'), 6)} | "
          f"{fmt(_value(row, 'cd'), 5)} |")
    rich = record["verification"]["richardson_cl"]
    w("")
    order = (f"Observed order of `cl` (f = 1, 0.71, 0.5): {fmt(rich['order'], 3)}; Richardson "
             f"value of `cl`: {fmt(rich['value'], 6)}.")
    w(f"{order} {rich['note']}" if rich["note"] else order)
    w(f"Spread of `ch_f` over f = 1, 0.71, 0.5 (band B3): {pct(band['B3']['items'][0]['value'])}"
      f" of the medium value ({band['B3']['status']}).")
    w("")
    start_state_text(w, record)
    w("Domain radius (band B4). The 60 c domain has two cases only: incidence +2 and flap +2. "
      "The section is symmetric, so `ch_f` is 0 at incidence 0 and flap 0, and a slope is "
      "`ch_f / 2` at the two radii. So the ratio of the slopes is the ratio of the `ch_f` "
      "values of the same case at 60 c and 30 c (a reading of the band, stated here).")
    w("")
    w("| Case | `ch_f`, 30 c | `ch_f`, 60 c | Change | `cl`, 30 c | `cl`, 60 c |")
    w("|---|---|---|---|---|---|")
    for (a, d), item in zip(((2.0, 0.0), (0.0, 2.0)), band["B4"]["items"], strict=True):
        near = find(rows, airfoil="naca0009", hinge=rc.HINGE_TOLL, re=rc.RE_TOLL, alpha_deg=a,
                    flap_deg=d)
        far = find(rows, airfoil="naca0009", hinge=rc.HINGE_TOLL, re=rc.RE_TOLL, alpha_deg=a,
                   flap_deg=d, radius_c=rc.RADIUS_FAR)
        w(f"| incidence {a:g}, flap {d:g} | {fmt(_value(near, 'ch_f'), 6)} | "
          f"{fmt(_value(far, 'ch_f'), 6)} | {pct(item['value'])} | {fmt(_value(near, 'cl'), 6)}"
          f" | {fmt(_value(far, 'cl'), 6)} |")
    w("")

    w("## 2. Validation: NACA 0009 against Toll, with XFOIL beside it")
    w("")
    w("Toll: `grumman1965`, tables 3.3.4.2-II (incidence) and 3.3.4.3-II (flap), the rows of "
      "the true contour (the values of `tests/solver/test_xfoil_hinge.py` and of check 2 of "
      "`docs/validation/flap_hinge.md`). Slopes of `ch_f` per degree, central differences over "
      "+-2 deg, Re 1.43e6. XFOIL: column (b), tripped. Bands: B1 (flap, 10 %), B2 (incidence, "
      "15 %).")
    w("")
    w("| Flap chord | Incidence slope: Toll, RANS, ratio, XFOIL, ratio | Flap slope: Toll, RANS,"
      " ratio, XFOIL, ratio | `ch_f(0, 0)` RANS |")
    w("|---|---|---|---|")
    for hinge in rc.TOLL_HINGES:
        chord = round(1.0 - hinge, 2)
        toll_a, toll_d = TOLL[chord]
        s = record["slopes"][f"naca0009 {hinge:g} {rc.RE_TOLL:.3g}"]
        r, x = s["rans"], s["xfoil"]
        w(f"| {chord:.2f} | {toll_a:.5f}, {fmt(r['dch_f_dalpha'], 4)}, "
          f"{ratio(r['dch_f_dalpha'], toll_a)}, {fmt(x['dch_f_dalpha'], 4)}, "
          f"{ratio(x['dch_f_dalpha'], toll_a)} | {toll_d:.4f}, {fmt(r['dch_f_ddelta'], 4)}, "
          f"{ratio(r['dch_f_ddelta'], toll_d)}, {fmt(x['dch_f_ddelta'], 4)}, "
          f"{ratio(x['dch_f_ddelta'], toll_d)} | {fmt(r['ch_f0'], 3)} |")
    w("")
    w("Mirror pairs (band B6, `abs(v(+) + v(-))`, limit 1e-5):")
    w("")
    w("| Pair | Value | Status |")
    w("|---|---|---|")
    for i in band["B6"]["items"]:
        w(f"| {i['name']} | {fmt(i['value'], 3)} | {i['status']} |")
    w("")
    w("The B6 values are smaller than the start-state spread of the URANS level that was "
      "measured on one case (section 1, \"The URANS level and its start state\").")
    w("")

    w("## 3. The owner's sections: POC front foil and MiniPOC front foil")
    w("")
    w("No measured hinge data exist for these sections: this is a comparison, with no band. "
      "Slopes per degree; (a) the table read at the RANS `cl`, (b) a new tripped XFOIL run.")
    w("")
    w("The POC section is that of the front-foil craft `tests/data/crafts/poc_front_b/"
      "poc_front_b.py` (file B; it was `vessels/poc/poc.py` until 2026-12-21, when that file "
      "became the full POC on file C).")
    w("")
    for info in record["tables"].values():
        w(f"- Table of `{info['airfoil']}` (hinge {info['hinge']:g}, key `{info['key']}`): "
          f"{info['state']}" + (f", store `{info['store']}`" if info.get("store") else "")
          + f"; Reynolds axis {fmt(info['re_range'][0], 4)} to {fmt(info['re_range'][1], 4)}; "
          f"flap axis {fmt(info['flap_range_deg'][0], 3)} to {fmt(info['flap_range_deg'][1], 3)}"
          " deg.")
    w("")
    w("| Section, Re | Incidence slope: RANS, (a), (b) | Flap slope: RANS, (a), (b) | "
      "`ch_f(0, 0)`: RANS, (a), (b) | `cl` slopes RANS: incidence, flap | Causes of (a) |")
    w("|---|---|---|---|---|---|")
    for label in record["owner_checks"]:
        s = record["slopes"][label]
        r, t, x = s["rans"], s["table"], s["xfoil"]
        causes = ", ".join(t.get("causes", [])) or "none"
        w(f"| {label} | {fmt(r['dch_f_dalpha'], 4)}, {fmt(t['dch_f_dalpha'], 4)}, "
          f"{fmt(x['dch_f_dalpha'], 4)} | {fmt(r['dch_f_ddelta'], 4)}, "
          f"{fmt(t['dch_f_ddelta'], 4)}, {fmt(x['dch_f_ddelta'], 4)} | {fmt(r['ch_f0'], 4)}, "
          f"{fmt(t['ch_f0'], 4)}, {fmt(x['ch_f0'], 4)} | {fmt(r['dcl_dalpha'], 4)}, "
          f"{fmt(r['dcl_ddelta'], 4)} | {causes} |")
    w("")

    w("## 4. Grid study of one POC case: Re 1e6, incidence 2 deg, flap 0")
    w("")
    w("| f | Cells | Class | `cl` | `ch_f` |")
    w("|---|---|---|---|---|")
    poc = record["poc_airfoil"]
    for f in rc.POC_GRIDS:
        row = find(rows, airfoil=poc, re=rc.POC_RES[0], alpha_deg=2.0, flap_deg=0.0, f=f)
        cells = None if row is None or not row["kept"] else row["cost"]["cells"]
        w(f"| {f:.4g} | {cells if cells is not None else '-'} | {class_text(row)} | "
          f"{fmt(_value(row, 'cl'), 6)} | {fmt(_value(row, 'ch_f'), 6)} |")
    g = record["poc_grid"]
    w("")
    w(f"Spread of `ch_f` over the three grids: {pct(g['spread_ch_f'])} of the medium value. "
      f"Observed order of `ch_f`: {fmt(g['richardson_ch_f']['order'], 3)}; Richardson value: "
      f"{fmt(g['richardson_ch_f']['value'], 6)}." + (f" {g['richardson_ch_f']['note']}" if
                                                    g["richardson_ch_f"]["note"] else "")
      + " No band.")
    w("")

    w("## 5. The trailing-edge effect: the steady cycle mean against the URANS mean")
    w("")
    w("For each case settled by URANS (and each case not settled): the steady run stopped in a "
      "limit cycle or at its iteration limit. The steady cycle mean and its half amplitude, "
      "the URANS time mean of the last window, the change (URANS - steady) / abs(steady), the "
      "peak to peak of `ch_f` and `cl` in the last window, and the period of `cl`.")
    w("")
    w("| Case | Class | `ch_f` steady mean +- half amplitude | `ch_f` URANS | Change | "
      "`cl` steady mean +- half amplitude | `cl` URANS | URANS ptp `ch_f`, `cl` | Period c/U |"
      " t end c/U |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    for row in rows:
        if not row["kept"] or row["urans"] is None:
            continue
        st, ur = row["steady"], row["urans"]
        uv = ur.get("value") or {}
        mean_chf = st["means"]["ch_f"]
        change = (None if not uv else (uv["ch_f"] - mean_chf) / abs(mean_chf)
                  if mean_chf else None)
        w(f"| {case_text(row['case'])} | {row['class']} | {fmt(mean_chf, 5)} +- "
          f"{fmt(st['half_amplitudes']['ch_f'], 2)} | {fmt(uv.get('ch_f'), 5)} | "
          f"{'-' if change is None else f'{100 * change:+.2f} %'} | {fmt(st['means']['cl'], 5)}"
          f" +- {fmt(st['half_amplitudes']['cl'], 2)} | {fmt(uv.get('cl'), 5)} | "
          f"{fmt(ur['ptp']['ch_f'], 2)}, {fmt(ur['ptp']['cl'], 2)} | {fmt(ur.get('period'), 3)}"
          f" | {fmt(ur.get('t_end'), 4)} |")
    w("")

    w("## 6. POC at flap 5 deg and 10 deg, incidence 0, Re 1e6")
    w("")
    w("| Flap | Class | Steady stop | `cl` | `ch_f` | Reversed wall shear from x | "
      "Near separation from x | (a) | (b) | Flags |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    for flap in rc.POC_FLAPS:
        row = find(rows, airfoil=poc, re=rc.POC_RES[0], alpha_deg=0.0, flap_deg=flap)
        if row is None or not row["kept"]:
            w(f"| {flap:g} | {class_text(row)} | - | - | - | - | - | "
              f"{table_text(row and row['table'])} | {table_text(row and row.get('xfoil'))} | - |")
            continue
        wall = row["wall"]
        w(f"| {flap:g} | {row['class']} | {row['steady']['stop']} | {fmt(_value(row, 'cl'), 5)}"
          f" | {fmt(_value(row, 'ch_f'), 5)} | {fmt(wall.get('reversed_x'), 4)} | "
          f"{fmt(wall.get('near_separation_x'), 4)} | {table_text(row['table'])} | "
          f"{table_text(row.get('xfoil'))} | {flags_text(row)} |")
    w("")

    w("## 7. All check points")
    w("")
    w("`ch_f`: the value of the case (\"-\" when it has none). Steady: the cycle mean +- the "
      "half amplitude of the steady run. Error: the second hinge moment `ch_own` against the "
      "`forces` value `ch_forces`, their absolute difference and the relative error (band B5).")
    w("")
    w("| Case | Class | `cl` | `ch_f` | Steady `ch_f` | (a) `ch_f` (causes) | (b) `ch_f` | "
      "Error | Flags |")
    w("|---|---|---|---|---|---|---|---|---|")
    for row in rows:
        if row["kept"]:
            st = row["steady"]
            steady = (f"{fmt(st['means']['ch_f'], 5)} +- {fmt(st['half_amplitudes']['ch_f'], 2)}")
            w(f"| {case_text(row['case'])} | {row['class']} | {fmt(_value(row, 'cl'), 5)} | "
              f"{fmt(_value(row, 'ch_f'), 5)} | {steady} | {table_text(row['table'])} | "
              f"{table_text(row.get('xfoil'))} | {b5_text(hinge_check(row))} | "
              f"{flags_text(row)} |")
        else:
            w(f"| {case_text(row['case'])} | {class_text(row)} | - | - | - | "
              f"{table_text(row['table'])} | "
              f"{table_text(row.get('xfoil'))} | - | - |")
    w("")

    w("## 8. Cost")
    w("")
    w("Measured wall time of each case (one core for each case, up to 12 cases at the same "
      "time), the cells, the steady iterations and the URANS steps.")
    w("")
    w("| Case | Cells | Steady iterations | URANS steps (t end, c/U) | Wall time |")
    w("|---|---|---|---|---|")
    total = 0.0
    for row in rows:
        if not row["kept"]:
            continue
        c = row["cost"]
        total += c["wall_s"] or 0.0
        urans = ("-" if c["urans_steps"] is None
                 else f"{c['urans_steps']} ({fmt(c['urans_t_end'], 4)})")
        w(f"| {case_text(row['case'])} | {c['cells']} | {c['iterations']} | {urans} | "
          f"{(c['wall_s'] or 0.0) / 60.0:.1f} min |")
    w("")
    w(f"Sum of the wall times of the kept cases: {total / 3600.0:.2f} h (core hours).")
    w("")
    w("## Make it again")
    w("")
    w("```")
    w("pixi run -e cfd python scripts/rans_section_cases.py --work FOLDER   # the missing cases")
    w("pixi run -e cfd python scripts/rans_section_record.py               # this record")
    w("pixi run pytest -q tests/validation/test_rans_section.py            # the bands")
    w("```")
    w("")
    return "\n".join(out)


# ---------------------------------------------------------------- the record


def clean(value: Any) -> Any:
    """`value` with each float that is not finite made `None` (JSON has no NaN)."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [clean(v) for v in value]
    return value


def make_record(data: Path, stores: Sequence[Path], xfoil: bool = True) -> dict[str, Any]:
    cases, kept = load(data)
    objects = case_objects(cases)
    tables = owner_tables(stores)
    failed = rc.read_failed(data)
    rows = make_rows(cases, kept, objects, tables, failed, xfoil=xfoil)
    poc_job = tables[_sha(part_jobs(rc.POC_FILE, rc.PART)[0].airfoil)]["job"]
    minipoc_job = tables[_sha(part_jobs(rc.MINIPOC_FILE, rc.PART)[0].airfoil)]["job"]

    slope_table: dict[str, Any] = {}
    for hinge in rc.TOLL_HINGES:
        slope_table[f"naca0009 {hinge:g} {rc.RE_TOLL:.3g}"] = {
            col: slopes(rows, "naca0009", hinge, rc.RE_TOLL, col)
            for col in ("rans", "xfoil")}
    owner_checks = []
    for job, res in ((poc_job, rc.POC_RES), (minipoc_job, (rc.MINIPOC_RE,))):
        for re in res:
            label = f"{job.airfoil.name} {job.hinge_x_over_c:g} {re:.3g}"
            owner_checks.append(label)
            slope_table[label] = {col: slopes(rows, job.airfoil.name,
                                              float(job.hinge_x_over_c), re, col)
                                  for col in ("rans", "table", "xfoil")}

    grid = [_value(find(rows, airfoil="naca0009", hinge=rc.HINGE_TOLL, re=rc.RE_TOLL,
                        alpha_deg=2.0, flap_deg=0.0, f=f), "cl") for f in rc.GRIDS[1:]]
    poc_name = poc_job.airfoil.name
    poc_grid = [_value(find(rows, airfoil=poc_name, re=rc.POC_RES[0], alpha_deg=2.0,
                            flap_deg=0.0, f=f), "ch_f") for f in rc.POC_GRIDS]
    table_info = {}
    for sha, info in tables.items():
        job = info["job"]
        assert job.flap_range_rad is not None
        table_info[sha] = {
            "airfoil": job.airfoil.name, "hinge": job.hinge_x_over_c, "key": job.key,
            "state": info["state"], "store": info["store"],
            "re_range": list(job.re_range),
            "flap_range_deg": [math.degrees(v) for v in job.flap_range_rad]}
    return clean({
        "maker": cases["maker"], "openfoam": cases["openfoam"],
        "made_from": {"keys": [e["key"] for e in cases["cases"]], "kept": sorted(kept),
                      "failed": failed},
        "stores": [home_text(s) for s in stores],
        "start_state": start_state(rows),
        "tables": table_info,
        "poc_airfoil": poc_name,
        "rows": rows,
        "slopes": slope_table,
        "owner_checks": owner_checks,
        "verification": {"richardson_cl": richardson(rc.GRIDS[1:], grid)},
        "poc_grid": {"spread_ch_f": spread(poc_grid, 1),
                     "richardson_ch_f": richardson(rc.POC_GRIDS, poc_grid)},
        "bands": bands(rows),
    })


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--store", type=Path, action="append",
                        help="a store folder with the XFOIL tables (give it one time or more)")
    parser.add_argument("--data", type=Path, default=rc.DATA,
                        help="the folder of cases.json and the kept results")
    parser.add_argument("--out", type=Path, default=DOC, help="the record document")
    args = parser.parse_args(argv)
    stores = [s.expanduser() for s in (args.store or DEFAULT_STORES)]
    record = make_record(args.data, stores)
    (args.data / rc.RECORD_FILE).write_text(json.dumps(record, indent=1, allow_nan=False) + "\n")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(document(record))
    n_kept = len(record["made_from"]["kept"])
    print(f"{n_kept} of {len(record['rows'])} cases kept; record {args.out}, "
          f"{args.data / rc.RECORD_FILE}")
    for b, info in record["bands"].items():
        print(f"{b}: {info['status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
